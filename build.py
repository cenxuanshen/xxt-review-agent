#!/usr/bin/env python3
"""把项目打包成单文件可执行程序，方便发给别人。

用法：python build.py
产物：dist/XXT-Review-Agent.exe（Windows）
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP_NAME = "XXT-Review-Agent"
INDEXES = [
    "https://pypi.org/simple",
    "https://mirrors.aliyun.com/pypi/simple",
]
SEP = ";" if os.name == "nt" else ":"

# 打包时排除用不到的重量级库，能明显减小体积
EXCLUDES = ["tkinter", "matplotlib", "numpy", "pandas", "PIL", "PyQt5", "scipy", "notebook"]


def run(cmd):
    print("$ " + " ".join(str(c) for c in cmd))
    subprocess.check_call([str(c) for c in cmd])


def ensure_pyinstaller():
    try:
        import PyInstaller  # noqa: F401
        return
    except ImportError:
        pass
    print("正在安装 PyInstaller ...")
    base = [sys.executable, "-m", "pip", "install", "--quiet", "pyinstaller"]
    last = None
    for index in INDEXES:
        try:
            subprocess.check_call(base + ["--index-url", index])
            return
        except subprocess.CalledProcessError as e:
            last = e
            print(f"从 {index} 安装失败，换下一个源...")
    raise SystemExit(f"PyInstaller 安装失败：{last}")


def main():
    print("=" * 60)
    print("  打包 学习通复习助手")
    print(f"  项目目录：{ROOT}")
    print("=" * 60)

    ensure_pyinstaller()

    for name in ("build", "dist"):
        target = ROOT / name
        if target.exists():
            print(f"清理 {target}")
            shutil.rmtree(target)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--console",
        "--name", APP_NAME,
        "--add-data", f"templates{SEP}templates",
        "--hidden-import", "bs4",
        "--hidden-import", "lxml.etree",
        "--hidden-import", "lxml._elementpath",
        "--hidden-import", "pypdf",
        "--hidden-import", "docx",
        "--hidden-import", "pptx",
        # 一键登录要用 Playwright 驱动系统浏览器，驱动文件必须一起打进去
        "--collect-all", "playwright",
    ]
    for mod in EXCLUDES:
        cmd += ["--exclude-module", mod]
    cmd.append("agent.py")
    run(cmd)

    exe = ROOT / "dist" / (APP_NAME + (".exe" if os.name == "nt" else ""))
    if not exe.exists():
        print("\n打包失败：没有找到产物。请把上面的报错发给我。")
        return 1

    guide = ROOT / "使用说明.txt"
    if guide.exists():
        shutil.copy(guide, ROOT / "dist" / guide.name)

    size_mb = exe.stat().st_size / 1024 / 1024
    print("\n" + "=" * 60)
    print(f"  打包完成：{exe}")
    print(f"  文件大小：{size_mb:.1f} MB")
    print(f"  把这个 exe 和「使用说明.txt」一起发给别人即可。")
    print(f"  对方首次运行会在 exe 旁边自动创建 data 文件夹存题库。")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
