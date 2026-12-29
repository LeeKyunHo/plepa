"""애니마 2B(28블록)용 LoRA·깊이 가이드를 2.9B(40블록) 모델에서 쓰도록 블록 번호만 옮깁니다. 원본은 그대로 둡니다."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import sys
from pathlib import Path

# 2.9B는 2B의 28블록 사이에 새 블록 12개를 끼운 구조입니다(가중치 유사도 0.99 이상으로 확인, 2026-12-30).
INSERTED = frozenset({2, 5, 8, 11, 14, 17, 21, 24, 27, 30, 33, 36})
BLOCK_MAP = dict(enumerate(j for j in range(40) if j not in INSERTED))
SUFFIX = "_29b"
_BLOCK_RE = re.compile(r"^((?:lora_unet|lllite_dit)_blocks_)(\d+)(?=_)")


def rename_key(key: str) -> str:
    return _BLOCK_RE.sub(lambda m: f"{m[1]}{BLOCK_MAP[int(m[2])]}", key)


def convert(source: Path) -> Path:
    target = source.with_name(f"{source.stem}{SUFFIX}{source.suffix}")
    if source.stem.endswith(SUFFIX) or target.exists():
        raise ValueError(f"이미 변환된 파일입니다: {target.name}")
    with source.open("rb") as src:
        header = json.loads(src.read(struct.unpack("<Q", src.read(8))[0]))
        renamed = {rename_key(key): value for key, value in header.items()}
        moved = sum(1 for key in header if _BLOCK_RE.match(key))
        if not moved or len(renamed) != len(header):
            raise ValueError(f"애니마 2B용 LoRA나 가이드가 아닙니다: {source.name}")
        raw = json.dumps(renamed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        raw += b" " * (-len(raw) % 8)
        with target.open("wb") as out:
            out.write(struct.pack("<Q", len(raw)) + raw)
            shutil.copyfileobj(src, out)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(prog="convert_anima_29b", description="애니마 2B용 LoRA·가이드를 2.9B용으로 변환")
    parser.add_argument("files", nargs="+", type=Path, help="변환할 safetensors 파일")
    for path in parser.parse_args().files:
        try:
            print(f"완료: {convert(path)}")
        except (OSError, ValueError, KeyError) as error:
            print(f"[오류] {error}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
