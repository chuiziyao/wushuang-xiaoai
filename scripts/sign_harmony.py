"""鸿蒙 HAP 本地签名（把 unsigned.hap 签成可安装 hap）。

HarmonyOS 安装到真机需要签名。调试/发布证书需华为开发者账号在 DevEco Studio
「Project Structure → Signing Configs」自动生成（.p12 / .cer / .p7b），或用
自有证书。本脚本调用 DevEco SDK 自带 hap-sign-tool.jar 做 localSign。

用法：
  python scripts/sign_harmony.py \
      --hap harmony/entry/build/default/outputs/default/entry-default-unsigned.hap \
      --keystore  my.p12 --key-alias myalias --keystore-pwd XXX --key-pwd XXX \
      --cert      my.cer --profile my.p7b \
      --out       dist/无双遥控器-v0.9.2-harmony-signed.hap

未提供证书时无法签名（HarmonyOS 不允许无签名真机安装）；可用 DevEco 打开
harmony/ 工程勾选 Automatically generate signature 一键生成调试证书后导出。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_TOOL = Path(
    r"C:\Program Files\Huawei\DevEco Studio\sdk\default\openharmony\toolchains\lib\hap-sign-tool.jar")


def find_tool() -> Path:
    if DEFAULT_TOOL.is_file():
        return DEFAULT_TOOL
    for base in (Path(r"C:\Program Files\Huawei\DevEco Studio"),
                 Path.home() / "AppData/Local/Huawei/Sdk"):
        hits = list(base.rglob("hap-sign-tool.jar"))
        if hits:
            return hits[0]
    raise SystemExit("未找到 hap-sign-tool.jar，请安装 DevEco Studio 或指定 --tool")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hap", required=True)
    ap.add_argument("--keystore", required=True)
    ap.add_argument("--key-alias", required=True)
    ap.add_argument("--keystore-pwd", required=True)
    ap.add_argument("--key-pwd", required=True)
    ap.add_argument("--cert", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tool", default=None)
    a = ap.parse_args()

    java = shutil.which("java")
    if not java:
        raise SystemExit("需要 java 在 PATH（可用 Android Studio jbr 或 DevEco 自带 jre）")
    tool = Path(a.tool) if a.tool else find_tool()
    cmd = [java, "-jar", str(tool), "sign-app",
           "-mode", "localSign", "-signAlg", "SHA256withECDSA",
           "-keyAlias", a.key_alias,
           "-keystoreFile", a.keystore, "-keystorePwd", a.keystore_pwd,
           "-keyPwd", a.key_pwd,
           "-appCertFile", a.cert, "-profileFile", a.profile,
           "-inFile", a.hap, "-outFile", a.out]
    r = subprocess.run(cmd, capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    if r.returncode != 0 or not Path(a.out).is_file():
        raise SystemExit("签名失败")
    print("已签名:", a.out)


if __name__ == "__main__":
    main()
