"""把 replay.html 一帧一帧截图，拼成 mp4 和 gif（用本机 Chrome + ffmpeg）。

用法：python tools/record_replay.py 实战记录/冒险4_通关      → 该目录下 replay.mp4 / replay.gif
  --fps 25        原速（1 拍 = 5 帧 = 0.2 秒）
  --pause-sec 6   喊停/死后的对话框停留几秒
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--fps", type=int, default=25)
    ap.add_argument("--pause-sec", type=float, default=6)
    ap.add_argument("--flash-sec", type=float, default=1.5)
    ap.add_argument("--gif-width", type=int, default=600)
    a = ap.parse_args()

    run = os.path.abspath(a.run_dir)
    subprocess.run([sys.executable, os.path.join(HERE, "render_replay.py"), run], check=True)
    page_url = "file:///" + os.path.join(run, "replay.html").replace("\\", "/") + "?rec=1"
    tmp = tempfile.mkdtemp(prefix="rec_")
    shots = []                                   # (文件, 持续秒数)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 820, "height": 900}, device_scale_factor=1)
        page.goto(page_url)
        page.wait_for_function("window.recN > 0")
        n = page.evaluate("window.recN")
        box = page.locator(".left")
        for f in range(n):
            st = page.evaluate(f"window.recStep({f})")
            path = os.path.join(tmp, f"{f:05d}.png")
            box.screenshot(path=path)
            dur = 1 / a.fps
            if st["ov"]:
                dur = a.pause_sec
            elif st["fl"]:
                dur = a.flash_sec
            shots.append((path, dur))
            if st["ov"] or st["fl"]:
                page.evaluate("window.recClear()")
            if f % 200 == 0:
                print(f"截图 {f}/{n}", flush=True)
        browser.close()

    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w", encoding="utf-8") as fh:
        for path, dur in shots:
            fh.write(f"file '{path.replace(os.sep, '/')}'\nduration {dur:.4f}\n")
        fh.write(f"file '{shots[-1][0].replace(os.sep, '/')}'\n")
    mp4 = os.path.join(run, "replay.mp4")
    gif = os.path.join(run, "replay.gif")
    vf = "pad=ceil(iw/2)*2:ceil(ih/2)*2"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                    "-vf", vf, "-r", str(a.fps), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", mp4],
                   check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-vf",
                    f"fps=10,scale={a.gif_width}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse",
                    gif], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    for f in (mp4, gif):
        print(f, f"{os.path.getsize(f) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
