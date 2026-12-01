"""c2s.exe（console）進入點：呼叫 character_to_spine.cli.main。與 APP 放在同一個 onedir，共用同一份編譯核心。"""
import sys

from character_to_spine.cli import main

if __name__ == "__main__":
    sys.exit(main())
