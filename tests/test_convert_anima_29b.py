"""2B용 LoRA·가이드의 블록 번호가 2.9B의 같은 블록으로 옮겨지는지 확인합니다."""

import json
import struct

import pytest

from scripts import convert_anima_29b as conv


def _write(path, keys, body=b"\x01\x02\x03\x04"):
    header = {k: {"dtype": "F16", "shape": [1], "data_offsets": [i * 2, i * 2 + 2]} for i, k in enumerate(keys)}
    raw = json.dumps({"__metadata__": {"a": "b"}, **header}).encode()
    path.write_bytes(struct.pack("<Q", len(raw)) + raw + body)
    return path


def test_block_map_skips_only_inserted_blocks():
    assert len(conv.BLOCK_MAP) == 28 and conv.BLOCK_MAP[0] == 0 and conv.BLOCK_MAP[2] == 3 and conv.BLOCK_MAP[27] == 39
    assert not conv.INSERTED & set(conv.BLOCK_MAP.values())


def test_convert_renames_blocks_and_keeps_weights(tmp_path):
    source = _write(tmp_path / "x_anima.safetensors", ["lora_unet_blocks_27_mlp_layer1.alpha", "lllite_dit_blocks_2_mlp_layer1.up.weight"])
    before = source.read_bytes()
    target = conv.convert(source)
    data = target.read_bytes()
    size = struct.unpack("<Q", data[:8])[0]
    header = json.loads(data[8:8 + size])
    assert set(header) == {"__metadata__", "lora_unet_blocks_39_mlp_layer1.alpha", "lllite_dit_blocks_3_mlp_layer1.up.weight"}
    assert data[8 + size:] == b"\x01\x02\x03\x04" and source.read_bytes() == before
    with pytest.raises(ValueError):
        conv.convert(source)


def test_rejects_other_loras(tmp_path):
    with pytest.raises(ValueError):
        conv.convert(_write(tmp_path / "sdxl.safetensors", ["lora_unet_input_blocks_1.alpha"]))
    assert len(list(tmp_path.iterdir())) == 1
