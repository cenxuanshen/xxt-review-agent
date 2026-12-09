#!/usr/bin/env python3
"""一键启动器（源码分发用）：检查依赖并启动本地服务。

用法：双击 start.bat（Windows）或在终端执行 python start.py
"""
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# 依次尝试：官方源 -> 阿里云镜像。不用默认源，避免本机 pip 配置指向坏索引。
INDEXES = [
    "https://pypi.org/simple",
    "https://mirrors.aliyun.com/pypi/simple",
]

# 模块名 -> pip 包名
DEPS = {
    "flask": "flask",
    "requests": "requests",
    "bs4": "beautifulsoup4",
    "lxml": "lxml",
    "pypdf": "pypdf",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "playwright": "playwright",
}


def missing_deps():
    return [pkg for mod, pkg in DEPS.items() if importlib.util.find_spec(mod) is None]


def install(packages):
    print("正在安装缺少的依赖：" + "、".join(packages))
    base = [sys.executable, "-m", "pip", "install", "--quiet"]
    for index in INDEXES:
        try:
            subprocess.check_call(base + ["--index-url", index] + packages)
            return True
        except subprocess.CalledProcessError:
            print(f"从 {index} 安装失败，换下一个源...")
    return False


def main():
    if sys.version_info < (3, 9):
        print(f"当前 Python {sys.version.split()[0]} 太旧，请安装 Python 3.9 或更高版本。")
        input("\n按回车退出...")
        return 1

    miss = missing_deps()
    if miss and not install(miss):
        print("\n依赖安装失败。请手动执行：")
        print(f"  {sys.executable} -m pip install -r \"{ROOT / 'requirements.txt'}\"")
        input("\n按回车退出...")
        return 1
    if miss:
        print("依赖已安装完成。\n")

    sys.path.insert(0, str(ROOT))
    import agent  # 依赖就绪后再导入

    agent.main()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已停止。")
