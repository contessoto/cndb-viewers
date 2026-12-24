"""Public source lists and assembly-aware annotation lookup from the pinned VMD data."""
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import urlsplit
from urllib.request import urlopen

DATA = Path(__file__).with_name("data")
ASSAYS = {"P": "ChIP-seq", "R": "RNA-seq", "A": "ATAC-seq"}


def source_name(path):
    """Keep query strings and opaque share IDs out of model and session names."""
    if not re.match(r"^https?://", str(path), re.I):
        return Path(path).name
    try:
        name = Path(urlsplit(str(path)).path).name
    except ValueError:
        return "Remote.cndb"  # Report malformed links in the reader, not a Qt slot.
    return name if name.lower().endswith(".cndb") else "Remote.cndb"


def ndb_files(ids):
    entries = {}
    for code in sorted(set(ids)):
        if re.fullmatch(r"[\w-][\w.-]*/[\w-][\w.-]*\.cndb", code, re.ASCII):
            study, file = code.split("/")
            entries[f"{file[:-5]}  ·  {study}"] = "https://ndb.rice.edu/d/" + code
    if not entries:
        raise ValueError("NDB returned no usable CNDB files. Keeping the bundled list.")
    return entries


def refresh():
    with urlopen("https://ndb.rice.edu/visual-preview/api/catalog", timeout=12) as r:
        raw = r.read(2**21 + 1)
    if len(raw) > 2**21:
        raise ValueError("Unexpected NDB catalog size")
    return ndb_files(re.findall(r'"id"\s*:\s*"([^"]+\.cndb)"', raw.decode()))


def matches(query, label):
    key = re.sub(r"[\W_]", "", label.lower())
    return all(re.sub(r"[\W_]", "", s.lower()) in key for s in query.split())


@dataclass(frozen=True)
class Track:
    assay: str
    label: str
    url: str
    size: int
    format: str


class Catalog:
    def __init__(self):
        self.ndb = ndb_files((DATA / "ndb-files.txt").read_text().splitlines())
        self.models, self.info, self.peaks = {}, {}, set()
        self.tracks = defaultdict(list)
        for name in ("encode-tracks", "encode-signals", "related-tracks"):
            for row in (DATA / (name + ".tsv")).read_text(encoding="utf-8").splitlines():
                kind, key, *fields = row.split("\t")
                if kind == "M":
                    experiment, url, build, sample = fields
                    label = f"{sample}  ·  {build}  ·  {key}  ·  {experiment}"
                    self.models[label] = url
                    self.info[key] = (f"{sample}  ·  {build}", url)
                else:
                    target, experiment, file, size, url, *origin = fields
                    tag = "related" if kind == "A" or origin == ["related"] else "input"
                    label = f"{target}  ·  {file}  ·  {experiment}  ·  {tag}"
                    if kind != "R":
                        self.peaks.add(file)
                    self.tracks[key].append(Track(ASSAYS[kind], label, url, int(size),
                                                  "bigwig" if kind == "R" else "peaks"))

    def local_format(self, path):
        name = Path(path).name.removesuffix(".gz")
        if name.split(".")[0] in self.peaks or name.lower().endswith(("narrowpeak", "broadpeak", "gappedpeak")):
            return "peaks"
        if name.lower().endswith((".bedgraph", ".bdg", ".bg")):
            return "bedgraph"
        return "bed"

    def metadata(self, path, group):
        file = source_name(path)
        match = re.search(r"(?:^|_)(chr[0-9XYM]+)$", group, re.I)
        if not match:
            match = re.search(r"(?:^|[_.-])(chr[0-9XYM]+)(?:[_.-]|$)", file, re.I)
        chrom = match.group(1) if match else ""
        key = Path(file).stem
        if re.fullmatch(r"GM12878-chr[0-9XY]+-500-frames\.cndb", file):
            label = "GM12878  ·  hg19"
            url = "https://ndb.rice.edu/d/Mello_etal_2026_GM12878_500-frames/" + file
            key = "GM12878-hg19"
            chrom = re.sub("^chr0+", "chr", chrom)
        else:
            label, url = self.info.get(key, ("", ""))
        remote = re.match(r"^https?://", str(path), re.I)
        if chrom and label and (path == url or (not remote and Path(path).is_file())):
            return chrom, label + "  ·  " + chrom, self.tracks[key]
        return chrom, "Local tracks  ·  Verify chromosome and assembly", []
