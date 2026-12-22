"""Build with a JDK 17, Android SDK platform 35 and Build Tools 35 on Windows."""
from argparse import ArgumentParser
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parents[2] / "data" / "local"
TOOLS = LOCAL / "android-tools"


def run(*command):
    subprocess.run([str(a) for a in command], check=True)


def main():
    args = ArgumentParser()
    args.add_argument("--jdk", type=Path, default=os.getenv("JAVA_HOME", TOOLS/"jdk17.0.21_1"))
    args.add_argument("--tools", type=Path, default=TOOLS/"android-15")
    args.add_argument("--platform", type=Path, default=TOOLS/"android-35"/"android.jar")
    args.add_argument("--local", type=Path, default=LOCAL/"android-signing")
    p = args.parse_args()
    java = p.jdk/"bin"
    bt = p.tools
    if not all(f.exists() for f in (java/"javac.exe", p.platform, bt/"aapt2.exe")):
        args.error("Supply --jdk, --tools and --platform paths. See the family guide.")
    p.local.mkdir(parents=True,exist_ok=True)
    key, pw = p.local/"test.p12", p.local/"password.txt"
    if not key.exists():
        pw.write_text(secrets.token_urlsafe(28), encoding="ascii")
    os.environ["SAFENET_TEST_PASSWORD"] = pw.read_text(encoding="ascii").strip()
    if not key.exists():
        run(java/"keytool.exe","-genkeypair","-keystore",key,"-storetype","PKCS12",
            "-storepass:env","SAFENET_TEST_PASSWORD","-alias","safenet-test","-keyalg","RSA",
            "-keysize","3072","-validity","3650","-dname","CN=SafeNet Local Test")
    with tempfile.TemporaryDirectory(dir=p.local) as tmp:
        work = Path(tmp)
        res = work/"res"/"drawable-nodpi"
        res.mkdir(parents=True)
        shutil.copyfile(HERE.parent/"dist"/"icon-192.png", res/"safenet.png")
        raw = work/"res"/"raw"
        raw.mkdir()
        shutil.copyfile(HERE.parent/"dist"/"alert.mp3", raw/"alert.mp3")
        run(bt/"aapt2.exe","compile","--dir",work/"res","-o",work/"res.zip")
        apk = work/"base.apk"
        run(bt/"aapt2.exe","link","-I",p.platform,"--manifest",HERE/"AndroidManifest.xml",
            "--java",work/"generated","-0","mp3","-o",apk,work/"res.zip")
        classes, dex = work/"classes", work/"dex"
        classes.mkdir()
        dex.mkdir()
        run(java/"javac.exe","-encoding","UTF-8","-source","8","-target","8","-bootclasspath",
            os.pathsep.join(map(str, (bt/"core-lambda-stubs.jar", p.platform))),
            "-d",classes,*sorted((HERE/"src").glob("*.java")),*(work/"generated").rglob("R.java"))
        run(java/"jar.exe","cf",work/"classes.jar","-C",classes,".")
        run(java/"java.exe","-cp",bt/"lib"/"d8.jar","com.android.tools.r8.D8","--lib",p.platform,
            "--min-api","26","--output",dex,work/"classes.jar")
        with ZipFile(apk, "a", compression=ZIP_DEFLATED) as package:
            package.write(dex/"classes.dex","classes.dex")
        run(bt/"zipalign.exe","-f","-p","4",apk,work/"aligned.apk")
        signer = (java/"java.exe","-jar",bt/"lib"/"apksigner.jar")
        signed = work/"SafeNet-GPS.apk"
        run(*signer,"sign","--ks",key,"--ks-pass","env:SAFENET_TEST_PASSWORD",
            "--v4-signing-enabled","false","--out",signed,work/"aligned.apk")
        run(*signer,"verify","--verbose","--print-certs",signed)
        run(bt/"zipalign.exe","-c","4",signed)
        shutil.copyfile(signed, HERE/signed.name)
        print(HERE/signed.name)


if __name__ == "__main__":
    main()
