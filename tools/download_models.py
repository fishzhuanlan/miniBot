# -*- coding: utf-8 -*-
"""下载小灵的三个本地模型（约 105MB，一次到位，全部免费开源模型）。

- silero_vad.onnx        语音活动检测 (2.3MB)
- whisper-tiny/           本地唤醒词粗转写 (~75MB, Systran/faster-whisper-tiny)
- voiceprint/campplus_zh.onnx  声纹识别 CAM++ (~28MB)

镜像顺序：国内可达性优先，失败自动换下一个。已存在的文件自动跳过，
--force 全部重新下载。
"""
import os
import sys
import time

import requests

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS = os.path.join(BASE, "body", "models")

WHISPER_FILES = ["config.json", "model.bin", "preprocessor_config.json",
                 "tokenizer.json", "vocabulary.txt"]
WHISPER_MIRRORS = [
    "https://hf-mirror.com/Systran/faster-whisper-tiny/resolve/main/",
    "https://huggingface.co/Systran/faster-whisper-tiny/resolve/main/",
]

# (目标相对路径, 候选URL列表)
FILES = [
    ("silero_vad.onnx", [
        "https://gh-proxy.com/https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
        "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
        "https://hf-mirror.com/snakers4/silero-vad/resolve/main/src/silero_vad/data/silero_vad.onnx",
    ]),
    # 注：sherpa-onnx 该 release tag 的官方拼写就是 recongision（带拼写错误），别"修正"它
    ("voiceprint/campplus_zh.onnx", [
        "https://gh-proxy.com/https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx",
        "https://ghfast.top/https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx",
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx",
    ]),
]

FORCE = "--force" in sys.argv


def fetch(url: str, dst: str) -> bool:
    try:
        with requests.get(url, stream=True, timeout=(10, 60)) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0)
            done = 0
            t0 = time.time()
            with open(dst + ".part", "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
                    done += len(chunk)
                    mb = done >> 20
                    if mb and mb % 5 == 0:
                        pct = f"{done * 100 // total}%" if total else f"{mb}MB"
                        print(f"\r  {os.path.basename(dst)} {pct} "
                              f"({time.time()-t0:.0f}s)", end="", flush=True)
            os.replace(dst + ".part", dst)
            print(f"\r  {os.path.basename(dst)} 完成 {done >> 20}MB          ")
            return True
    except Exception as e:
        print(f"\r  {url[:60]}... 失败: {str(e)[:60]}")
        return False


def main():
    jobs = list(FILES)
    for f in WHISPER_FILES:
        jobs.append((f"whisper-tiny/{f}",
                     [m + f for m in WHISPER_MIRRORS]))
    ok = skip = fail = 0
    for rel, urls in jobs:
        dst = os.path.join(MODELS, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst) and not FORCE:
            print(f"  {rel} 已存在，跳过")
            skip += 1
            continue
        print(f"下载 {rel} ...")
        if any(fetch(u, dst) for u in urls):
            ok += 1
        else:
            fail += 1
    print(f"\n完成 {ok} 跳过 {skip} 失败 {fail}")
    if fail:
        print("有下载失败：请重跑本脚本（断点续传不支持的会重来），"
              "或手动按脚本里的 URL 下载放到 body/models/ 对应位置。")
        sys.exit(1)
    print("模型全部就绪。")


if __name__ == "__main__":
    main()
