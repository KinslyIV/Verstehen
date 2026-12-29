import sys
import time
from pathlib import Path

from verstehen.pdf import operations as inproc

from verstehen.jobs.workers import pdf_ops


def heavy():
    return "pymupdf" in sys.modules


rows = []
for p in sorted(Path(sys.argv[1]).glob("*.pdf")):
    t = time.time()
    n = pdf_ops.pdf_info(p)
    rows.append(
        (
            p,
            n,
            [
                pdf_ops.pdf_extract(p, "1-20"),
                pdf_ops.pdf_search(p, "the", 1, True)[:200],
                pdf_ops.pdf_render(p, "1-3", 150),
            ],
            time.time() - t,
        )
    )
assert not heavy(), "MuPDF loaded in the app process"
print("app process free of MuPDF: yes")
for p, n, got, dt in rows:
    d = p.read_bytes()
    t = time.time()
    want = [
        inproc.pdf_extract(d, "1-20"),
        inproc.pdf_search(d, inproc.compile_query("the", True), 1)[:200],
        inproc.pdf_render(d, "1-3", 150),
    ]
    info = {k: v for k, v in n.items() if k != "path"} == inproc.pdf_info(d)
    print(
        p.name,
        f"{len(d) / 1e6:.1f} MB",
        n["page_count"],
        "pages | info",
        info,
        "text",
        got[0] == want[0],
        "search",
        got[1] == want[1],
        "images",
        got[2] == want[2],
        f"| new {dt:.1f}s old {time.time() - t:.1f}s",
    )
