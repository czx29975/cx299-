# -*- coding: utf-8 -*-
"""把 app/ 的「代码 + web 页面」同步到 cloud/ 上线包。

    python scripts/sync_cloud.py            # 只打印 diff 清单，不写任何文件
    python scripts/sync_cloud.py --apply    # 打印清单并真正同步
    python scripts/sync_cloud.py --apply --prune   # 顺带删掉云端多余的旧文件

规则：
  * 只同步 app/*.py 与 app/web/**（白名单后缀），config.json / data/ / certs/ /
    __pycache__ / .tmp* / 任何密钥、证书、数据库一律不碰，也不删除云端自己的 data/。
  * web 下以 "_" 或 "." 开头的文件（如调试页 _shot.html）永远不传。
  * 所有文本统一换成 LF 再比较和写入，避免 CRLF/LF 混用造成"整文件都变了"的假 diff。
"""
import argparse
import difflib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "app")
DST = os.path.join(ROOT, "cloud")

WEB_EXTS = {".html", ".css", ".js", ".svg", ".png", ".jpg", ".jpeg", ".webp",
            ".ico", ".webmanifest", ".json", ".woff2", ".map"}
SKIP_DIRS = {"__pycache__", ".git", "data", "certs", ".tmp_f2", "tmp", "temp"}
TEXT_EXTS = {".py", ".html", ".css", ".js", ".svg", ".webmanifest", ".json", ".txt", ".md"}


def norm(data: bytes) -> bytes:
    """统一换行符为 LF（只对文本文件调用）。"""
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def is_text(path):
    return os.path.splitext(path)[1].lower() in TEXT_EXTS


def read_norm(path):
    with open(path, "rb") as f:
        data = f.read()
    return norm(data) if is_text(path) else data


def collect():
    """返回 {相对路径: 绝对路径}，相对路径以 app/ 或 web/ 开头。"""
    files = {}

    # 1) app 根目录的 .py（不含子目录）
    for name in sorted(os.listdir(SRC)):
        p = os.path.join(SRC, name)
        if os.path.isfile(p) and name.endswith(".py"):
            files["/" + name] = p

    # 2) app/web 递归
    web = os.path.join(SRC, "web")
    for base, dirs, names in os.walk(web):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for n in sorted(names):
            if n.startswith(("_", ".")):
                continue
            if os.path.splitext(n)[1].lower() not in WEB_EXTS:
                continue
            full = os.path.join(base, n)
            rel = os.path.relpath(full, SRC).replace("\\", "/")   # web/...
            files["/" + rel] = full
    return files


def target_of(rel):
    return os.path.join(DST, rel.lstrip("/").replace("/", os.sep))


def line_delta(old_text, new_text):
    a = old_text.splitlines()
    b = new_text.splitlines()
    diff = list(difflib.unified_diff(a, b, lineterm="", n=0))
    add = sum(1 for x in diff if x.startswith("+") and not x.startswith("+++"))
    rem = sum(1 for x in diff if x.startswith("-") and not x.startswith("---"))
    return add, rem, len(a), len(b)


def main():
    ap = argparse.ArgumentParser(description="同步 app → cloud（只同步代码与 web）")
    ap.add_argument("--apply", action="store_true", help="真正写入 cloud/（默认只预览）")
    ap.add_argument("--prune", action="store_true", help="删除 cloud/ 里源端已不存在的同步范围内文件")
    args = ap.parse_args()

    if not os.path.isdir(SRC) or not os.path.isdir(DST):
        print("找不到 app/ 或 cloud/，请在仓库根目录运行")
        return 2

    files = collect()
    added, changed, same = [], [], []
    stale = []

    for rel, full in sorted(files.items()):
        dst = target_of(rel)
        new = read_norm(full)
        if not os.path.exists(dst):
            added.append((rel, len(new.splitlines()) if is_text(full) else len(new)))
            continue
        old = read_norm(dst)
        if old == new:
            same.append(rel)
            continue
        if is_text(full):
            a, r, la, lb = line_delta(old.decode("utf-8", "replace"), new.decode("utf-8", "replace"))
            changed.append((rel, a, r, la, lb))
        else:
            changed.append((rel, None, None, len(old), len(new)))

    # 云端有、源端没有的同步范围内文件（不动 data/ 等目录）
    src_rels = set(files)
    scan_roots = [DST]
    for base, dirs, names in os.walk(DST):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        if os.path.basename(base) == "data" or os.path.relpath(base, DST).startswith("data"):
            dirs[:] = []
            continue
        for n in names:
            full = os.path.join(base, n)
            relp = os.path.relpath(full, DST).replace("\\", "/")
            if relp == "config.json":
                continue
            if "/" not in relp:
                if not n.endswith(".py"):
                    continue
            else:
                if not relp.startswith("web/"):
                    continue
                if n.startswith(("_", ".")) or os.path.splitext(n)[1].lower() not in WEB_EXTS:
                    continue
            if "/" + relp not in src_rels:
                stale.append("/" + relp)

    print("=" * 72)
    print("  同步方向：%s  →  %s" % (SRC, DST))
    print("  模式：%s" % ("APPLY（会写入）" if args.apply else "PREVIEW（只读，不写入）"))
    print("  同步范围：app/*.py  +  app/web/**（白名单后缀）")
    print("  明确排除：data/  certs/  config.json  __pycache__  .tmp_*  _*.html  密钥/证书/数据库")
    print("=" * 72)
    print("  新增 %d 个，修改 %d 个，相同 %d 个，云端多余 %d 个" %
          (len(added), len(changed), len(same), len(stale)))
    print("")

    if added:
        print("  [新增]")
        for rel, n in added:
            print("    + %-34s %s 行" % (rel, n))
        print("")
    if changed:
        print("  [修改]")
        for rel, a, r, la, lb in changed:
            if a is None:
                print("    ~ %-34s 二进制 %d → %d 字节" % (rel, la, lb))
            else:
                print("    ~ %-34s +%d / -%d 行（%d → %d）" % (rel, a, r, la, lb))
        print("")
    if stale:
        print("  [云端多余 / 本次不处理]")
        for rel in stale:
            print("    ! %s%s" % (rel, "" if args.prune else "   （加 --prune 才删除）"))
        print("")

    if not args.apply:
        print("  预览结束，未写入任何文件。确认无误后加 --apply 执行。")
        return 0

    # ---- 写入 ----
    for rel, _ in added:
        full = files[rel]
        dst = target_of(rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as f:
            f.write(read_norm(full))
    for rel, a, _r, _la, _lb in changed:
        full = files[rel]
        dst = target_of(rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, "wb") as f:
            f.write(read_norm(full))
    if args.prune:
        for rel in stale:
            try:
                os.remove(target_of(rel))
                print("    - 已删除云端多余文件 %s" % rel)
            except OSError as ex:
                print("    ! 删除失败 %s：%s" % (rel, ex))

    print("  已写入：新增 %d，修改 %d%s" %
          (len(added), len(changed), ("，删除 %d" % len(stale)) if args.prune else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
