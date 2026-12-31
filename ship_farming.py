from capture import get_active_window, capture_window
import keyboard
import cv2
import time
import pyautogui as pg
import numpy as np
from pathlib import Path
import argparse

# =========================
# 設定
# =========================

# 引数設定
# parser = argparse.ArgumentParser(
#   description="FF4PR 自動歩行狩りツール"
# )

# group = parser.add_mutually_exclusive_group()
# group.add_argument(
#   "-ws",
#   action="store_true",
#   help="上下移動"
# )
# group.add_argument(
#   "-ad",
#   action="store_true",
#   help="左右移動"
# )

# parser.add_argument(
#   "-fast",
#   "--fast",
#   action="store_true",
#   help="高速移動モード (移動キー長押し)"
# )

# parser.add_argument(
#   "--move",
#   type=float,
#   default=1.0,
#   help="片方向への移動時間 (デフォルト: 1.0)"
# )

# args = parser.parse_args()

# if not args.ws and not args.ad:
#   parser.error("移動方向を指定してください (-ws または -ad)")


THRESHOLD = 0.85          # マッチング精度
KEY_INTERVAL = 0.05       # キー入力間隔
START_WAIT = 5            # 開始までの猶予
STOP_KEY = "f8"           # 緊急停止キー
FIELD_RESET_WAIT = 1.0    # フィールド離脱判定時間
FIELD_RESUME_WAIT = 0.5   # フィールド復帰待機時間
RESULT_THRESHOLD = 0.90   # リザルト画面マッチング精度
RESULT_INTERVAL = 0.2     # リザルト画面の待機時間

# 飛空艇の固定座標
SHIP_REGION = (604, 340, 676, 402)

# 検証用画像の読み込み (グレースケール)
left_img = cv2.imread("templates/ship_left.png", cv2.IMREAD_GRAYSCALE)
right_img = cv2.imread("templates/ship_right.png", cv2.IMREAD_GRAYSCALE)
result1_img = cv2.imread("templates/result1.png", cv2.IMREAD_GRAYSCALE)
result2_img = cv2.imread("templates/result2.png", cv2.IMREAD_GRAYSCALE)

# 検証用画像の切り出し
left_template = left_img[340:402, 604:676]
right_template = right_img[340:402, 604:676]
result1_template = result1_img[115:173, 80:196]
result2_template = result2_img[116:145, 347:486]

# 飛空艇向き辞書化
SHIP_TEMPLATES = {
  "left": left_template,
  "right": right_template
}

pg.FAILSAFE = True
hwnd = None


# =========================
# 共通処理
# =========================

# 緊急停止処理
def check_stop():
  # F8キーによる手動停止
  if keyboard.is_pressed(STOP_KEY):
    raise KeyboardInterrupt

# フォーカス監視処理
def wait_for_focus(hwnd):
  check_stop()

  if get_active_window() == hwnd:
    return

  print("フォーカス喪失: 一時停止")

  while get_active_window() != hwnd:
    check_stop()
    time.sleep(0.1)

  print("フォーカス復帰: 再開")

# テンプレートとの一致度を取得
def match_name(region, template):
  result = cv2.matchTemplate(
    region,
    template,
    cv2.TM_CCOEFF_NORMED
  )

  _, max_val, _, max_loc = cv2.minMaxLoc(result)

  return max_val

# 画像キャプチャ関数
def capture_screen(hwnd):
  screenshot = capture_window(hwnd)
  return np.array(screenshot.convert("L"))

# =========================
# 移動処理
# =========================

# 船の方向判定
def detect_ship_direction(image):
  region = image[325:420, 590:690]

  scores = {
    direction: match_name(region, template)
    for direction, template in SHIP_TEMPLATES.items()
  }

  direction = max(scores, key=scores.get)

  if scores[direction] >= THRESHOLD:
    return direction

  return "unknown"

def move_ship(hwnd, direction):
  check_stop()

  if get_active_window() != hwnd:
    raise RuntimeError("移動入力中にフォーカス喪失")

  if direction == "left":
    pg.press("d")

  elif direction == "right":
    pg. press("a")

  time.sleep(KEY_INTERVAL)

# =========================
# 戦闘処理
# =========================

# リザルト画面判定
def detect_result_screen(image):
  region1 = image[108:180, 75:205]
  region2 = image[108:155, 340:495]

  if match_name(region1, result1_template) >= RESULT_THRESHOLD:
    return "result1"

  if match_name(region2, result2_template) >= RESULT_THRESHOLD:
    return "result2"

  return "unknown"

# =========================
# メイン処理
# =========================

def main():
  global hwnd
  direction = None
  start_time = time.monotonic()

  try:
    print(f"{START_WAIT}秒後に開始します")
    print(f"緊急停止: {STOP_KEY.upper()}キー")
    time.sleep(START_WAIT)

    # アクティブウィンドウを記憶
    hwnd = get_active_window()
    print(f"ウィンドウ取得: {hwnd}")

    # フラグの初期化
    previous_direction = None
    unknown_since = None
    field_lost = False
    handled_results = set()

    while True:
      check_stop()
      wait_for_focus(hwnd)

      # ゲーム画面の取得
      image = capture_screen(hwnd)

      # フォーカス監視
      if get_active_window() != hwnd:
        continue

      # 飛空艇の向き判定取得
      direction = detect_ship_direction(image)

      # 向きを取得できなかった場合
      if direction == "unknown":
        result = detect_result_screen(image)

        if result != "unknown":
          field_lost = True

          if result not in handled_results:
            # print(f"[RESULT] {result} 検知", flush=True)
            time.sleep(RESULT_INTERVAL)

            check_stop()

            if get_active_window() != hwnd:
              continue

            # リザルト画面が残っていることを再確認
            if detect_result_screen(capture_screen(hwnd)) != result:
              continue

            if get_active_window() != hwnd:
              continue

            pg.press("enter")
            handled_results.add(result)

          else:
            time.sleep(0.1)

          continue

        if unknown_since is None:
          unknown_since = time.monotonic()

        # 一定時間連続で認識できなければフィールド離脱扱い
        if (
          not field_lost
          and time.monotonic() - unknown_since >= FIELD_RESET_WAIT
        ):
          field_lost = True
          # print("[WAIT] フィールド離脱検知", flush=True)

        time.sleep(0.1)
        continue

      # フィールド復帰時の処理
      if field_lost:
        # print("[RESUME] フィールド復帰", flush=True)
        previous_direction = None
        field_lost = False
        unknown_since = None
        handled_results.clear()

        # ゲーム側の操作受付開始まで待機
        time.sleep(FIELD_RESUME_WAIT)
        continue

      unknown_since = None

      # 飛空艇の移動処理
      if direction != previous_direction:
        # print(f"飛空艇の向き: {direction}", flush=True)
        move_ship(hwnd, direction)
        previous_direction = direction

      time.sleep(0.1)

  except KeyboardInterrupt:
    print("手動停止しました")

  except pg.FailSafeException:
    print("緊急停止しました")

  except RuntimeError as e:
    print(f"緊急停止: {e}")

  finally:
    # 停止時に移動キーを確実に解放
    pg.FAILSAFE = False

    elapsed = time.monotonic() - start_time

    print("--------------------")
    print(f"経過時間: {elapsed / 60:.1f}分")
    print("--------------------")

if __name__ == "__main__":
  main()