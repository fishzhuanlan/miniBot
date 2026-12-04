# -*- coding: utf-8 -*-
"""A4 硬件测试：CAP_DSHOW 打开摄像头，连抓 3 帧取末帧存 jpg。"""
import time
import cv2

OUT = "snapshots/test_camera.jpg"

def main():
    t0 = time.time()
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        print("[test_camera] FAIL: 打不开摄像头")
        return
    print(f"[test_camera] 打开耗时 {time.time()-t0:.2f}s")
    frame = None
    for i in range(3):  # 前几帧给自动曝光预热
        ok, frame = cap.read()
        time.sleep(0.15)
    cap.release()
    if not ok or frame is None:
        print("[test_camera] FAIL: 读不到帧")
        return
    import os
    os.makedirs("snapshots", exist_ok=True)
    cv2.imwrite(OUT, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
    h, w = frame.shape[:2]
    print(f"[test_camera] OK: {w}x{h} 已存 {OUT}")

if __name__ == "__main__":
    main()
