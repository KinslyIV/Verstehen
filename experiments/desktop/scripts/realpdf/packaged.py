import sys
from pathlib import Path

from verstehen.pdf.client import pdf_worker

from verstehen.jobs.workers import pdf_ops

binary, folder = map(Path, sys.argv[1:])
want = {
    p.name: (
        pdf_ops.pdf_info(p),
        pdf_ops.pdf_extract(p, "1-5"),
        pdf_ops.pdf_render(p, "1"),
    )
    for p in folder.glob("*.pdf")
}
pdf_worker.stop_child()
sys.frozen = True
sys.executable = str(binary.resolve())
for p in folder.glob("*.pdf"):
    got = (
        pdf_ops.pdf_info(p),
        pdf_ops.pdf_extract(p, "1-5"),
        pdf_ops.pdf_render(p, "1"),
    )
    pid = pdf_worker.child.process.pid
    pss = [
        line.split()[1]
        for line in open(f"/proc/{pid}/smaps_rollup")
        if line.startswith("Pss:")
    ][0]
    print(
        p.name,
        "packaged result identical",
        got == want[p.name],
        "child",
        Path(f"/proc/{pid}/exe").resolve().name,
        int(pss) // 1024,
        "MB",
    )
