from capture import get_active_window, capture_window

import time
import pyautogui as pg
import keyboard
import pytesseract
import cv2
import json
import numpy as np
import argparse
from pathlib import Path

# =========================
# 設定
# =========================

# JSONファイルのパス
BASE_DIR = Path(__file__).resolve().parent
STEAL_ITEMS_FILE = BASE_DIR / "steal_items.json"

# 盗みアイテム情報の読み込み
def load_steal_items(monster_name):
  with STEAL_ITEMS_FILE.open("r", encoding="utf-8") as f:
    data = json.load(f)

  if monster_name not in data:
    raise RuntimeError(f"未登録のモンスター: {monster_name}")

  print(data[monster_name])
  return data[monster_name]

# 文字列 -> 真偽値への変換
def str_to_bool(value):
  value = value.lower()
  if value in ("true", "on"):
    return True
  if value in ("false", "off"):
    return False
  raise argparse.ArgumentTypeError(
    "true / false / on / off を指定してください"
  )

# 引数設定
parser = argparse.ArgumentParser(
  description="FF5PR レア盗み自動化ツール"
)
parser.add_argument(
  "monster",
  help="対象モンスター名"
)
parser.add_argument(
  "--debug",
  type=str_to_bool,
  default=False,
  help="デバッグモード (true/false/on/off)"
)
args = parser.parse_args()

# 引数から該当モンスターの盗み情報を設定
items = load_steal_items(args.monster)
NORMAL_ITEM = items["normal"]
RARE_ITEM = items["rare"]

# 盗み成功メッセージを生成
OCR_TRANSLATION = str.maketrans(
  "パピプペポぱぴぷぺぽ",
  "バビブベボばびぶべぼ"
)
def make_steal_messages(item, aliases):
  if item is None:
    return set()

  names = {item, *aliases}
  names.update(
    name.translate(OCR_TRANSLATION)
    for name in list(names)
  )

  return {
    f"{name}を盗んだ"
    for name in names
  }

NORMAL_MESSAGES = make_steal_messages(
  items["normal"],
  items.get("normal_aliases", [])
)

RARE_MESSAGES = make_steal_messages(
  items["rare"],
  items.get("rare_aliases", [])
)


# Tesseract本体のパス (標準的なインストール先)
pytesseract.pytesseract.tesseract_cmd = (
  r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# コマンド表示の固定座標
COMMAND_REGION = (80, 595, 260, 720)
# 盗むメッセージの固定座標
MESSAGE_REGION = (205, 47, 1070, 94)

# 各コマンド実行
# たたかう
ATTACK_KEYS = ("enter", "enter")
# たたかう(ターゲット選択まで)
HOLD_KEYS = ("enter",)
# ぬすむ
STEAL_KEYS = ("s", "enter", "enter")
# リターン
RETURN_KEYS = ("s", "s", "enter", "x", "a", "enter", "enter")

START_WAIT = 5          # 開始までの猶予
CHECK_INTERVAL = 0.1    # コマンド表示待機
STOP_KEY = "f8"         # 緊急停止キー
ACTION_WAIT = 0.5       # コマンド入力待機時間
KEY_INTERVAL = 0.20     # キー入力間隔
RETURN_WAIT = 5.0       # バトル再開までの待機時間
SUCCESS_MODE = "stop"   # stop / kill
DEBUG = args.debug      # デバッグモード


# OCR設定
SCALE = 2
THRESHOLD = 170

# =========================
# 共通処理
# =========================

# 緊急停止処理
def check_stop():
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

# =========================
# 画面処理
# =========================

# OCR用の画像前処理
def preprocess(image):
  # グレースケール化
  gray = cv2.cvtColor(
    np.array(image.convert("RGB")),
    cv2.COLOR_RGB2GRAY
  )

  # 画像を拡大
  gray = cv2.resize(
    gray,
    None,
    fx=SCALE,
    fy=SCALE,
    interpolation=cv2.INTER_CUBIC
  )

  # 白文字を黒文字に変換
  _, binary = cv2.threshold(
    gray,
    THRESHOLD,
    255,
    cv2.THRESH_BINARY_INV
  )

  return binary

# =========================
# 戦闘処理
# =========================
def is_command_ready(screenshot):
  cropped = screenshot.crop(COMMAND_REGION)
  binary = preprocess(cropped)

  text = pytesseract.image_to_string(
    binary,
    lang="jpn",
    config="--psm 6"
  )

  text = "".join(text.split())

  commands = (
    "たたかう",
    "ぬすむ",
    "じくう",
    "アイテム"
  )

  return all(cmd in text for cmd in commands)

# コマンドが表示されるまで待機
def wait_for_command(hwnd):
  while True:
    wait_for_focus(hwnd)
    screenshot = capture_window(hwnd)

    if is_command_ready(screenshot):
      return

    time.sleep(CHECK_INTERVAL)

# 指定されたコマンドを実行
def execute_keys(hwnd, keys):
  check_stop()
  time.sleep(ACTION_WAIT)

  # コマンド受付待機
  wait_for_command(hwnd)

  for key in keys:
    check_stop()

    if get_active_window() != hwnd:
      raise RuntimeError("キー入力中にフォーカス喪失")

    pg.press(key)
    time.sleep(KEY_INTERVAL)

# =========================
# メイン処理
# =========================
def main():
  global hwnd
  steal_pending = False
  return_pending = False
  start_time = time.monotonic()

  try:
    print(f"{START_WAIT}秒後に開始します")
    print(f"緊急停止: {STOP_KEY.upper()}キー")
    time.sleep(START_WAIT)

    hwnd = get_active_window()
    last_text = ""
    print("OCR監視開始 (F8で終了)")

    while True:
      wait_for_focus(hwnd)
      # ゲーム画面キャプチャ
      screenshot = capture_window(hwnd)

      # 「ぬすむ」の実行待機
      if not steal_pending:
        # コマンドが表示されたら「ぬすむ」を実行
        print("[START] ぬすむ実行待機")
        execute_keys(hwnd, STEAL_KEYS)
        steal_pending = True
        continue

      # メッセージ部分切り抜き
      cropped = screenshot.crop(MESSAGE_REGION)

      # OCR用前処理
      binary = preprocess(cropped)

      # 文字認識
      text = pytesseract.image_to_string(
        binary,
        lang="jpn",
        config="--psm 11"
      )

      # デバッグ処理
      if DEBUG:
        print(f"[OCR RAW] {text!r}", flush=True)

      if DEBUG and not text.strip():
        debug_dir = BASE_DIR / "debug"
        debug_dir.mkdir(exist_ok=True)
        timestamp = time.time_ns()
        cropped.save(debug_dir / f"raw_{timestamp}.png")
        cv2.imwrite(
          str(debug_dir / f"binary_{timestamp}.png"),
          binary
        )
        print("[DEBUG] 画像保存完了", flush=True)

      # 空白・改行除去
      text = "".join(text.split())

      # 認識結果が変化した場合のみ出力
      if text and text != last_text:
        # リターン発動待ち
        if return_pending:
          if text == "リターン":
            print("[RETURN] リターン実行", flush=True)
            return_pending = False
            # リターンによる戦闘再開待機
            time.sleep(RETURN_WAIT)
            # 「ぬすむ」フラグをリセット
            steal_pending = False

        # レア盗み成功
        if text in RARE_MESSAGES:
          print("[SUCCESS] レア盗み成功", flush=True)

          if SUCCESS_MODE == "stop":
            execute_keys(hwnd, HOLD_KEYS)
            print("[STOP] ターゲット選択状態で終了", flush=True)
            break

        # 通常盗み成功
        elif text in NORMAL_MESSAGES:
          print("[NORMAL] リターン選択", flush=True)
          execute_keys(hwnd, RETURN_KEYS)
          return_pending = True

        # 盗み失敗
        elif text == "盗みそこなった":
          print("[RETRY] 次の盗み入力待機", flush=True)
          steal_pending = False

      last_text = text

  except KeyboardInterrupt:
    print("手動停止しました")

  except pg.FailSafeException:
    print("緊急停止しました")

  except RuntimeError as e:
    print(f"緊急停止: {e}")

  finally:
    elapsed = time.monotonic() - start_time


if __name__ == "__main__":
  main()
