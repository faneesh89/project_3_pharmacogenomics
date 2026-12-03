# db_verifier.py — self-verifying allele database (v2)
# ─────────────────────────────────────────────────────────────────────
# v1 → v2 :
#   v1 asserted ALT equality per rsID; its first real run flagged 5
#   "conflicts" that were ClinVar data reality, not bugs:
#   - ALT='.' rows assert NO allele (rs16947, rs1799853, rs9923231)
#   - one rsID across different real alleles (rs4244285, rs3918290)
#     is a dbSNP merge artifact.
#   The caller's contract is rsID-ONLY identity (allele_caller.py):
#   ALT never enters matching. v2 aligns the verifier to that SAME
#   contract: '.'-ALT rows excluded from the harvest, genuine allele
#   disagreements documented as ambiguous rows, hard stop only when
#   a called rsID has no record at all.
# ─────────────────────────────────────────────────────────────────────
import re
import sys

_RS_RE = re.compile(r'(?:^|;)RS=(\d+)(?:;|$)')


def harvest_rs_map(pgx_variants):
    """rsid(int) -> {'chrom','pos','ref','alt'}. ALT='.' records assert
    no allele and are excluded (counted). First real occurrence wins
    (same policy as caller dedupe); disagreements collected, never dropped."""
    rs_map = {}
    conflicts = []
    no_rs_count = 0
    no_alt_count = 0
    exact_dups = 0

    for v in pgx_variants:
        m = _RS_RE.search(v['INFO'])
        if not m:
            no_rs_count += 1
            continue
        if v['ALT'] == '.':
            no_alt_count += 1
            continue
        rsid = int(m.group(1))
        entry = {'chrom': v['CHROM'], 'pos': v['POS'], 'ref': v['REF'], 'alt': v['ALT']}
        if rsid in rs_map:
            if rs_map[rsid] != entry:
                conflicts.append((rsid, rs_map[rsid], entry))
            else:
                exact_dups += 1
        else:
            rs_map[rsid] = entry

    return rs_map, conflicts, no_rs_count, no_alt_count, exact_dups


def _normalize_rs(rs):
    """Accept 'rs3892097', '3892097', or 3892097 -> int."""
    return int(str(rs).lower().replace('rs', ''))


def verify_allele_db(pgx_variants, alleles):
    """Hard-stop only when a CALLED rsID has no backing record at all.
    Genuine allele disagreements are documented as ambiguous rows and
    do not stop the run (rsID-only identity contract)."""
    rs_map, conflicts, no_rs_count, no_alt_count, exact_dups = harvest_rs_map(pgx_variants)

    conflict_by_rs = {}
    for rsid, first, dup in conflicts:
        conflict_by_rs.setdefault(rsid, []).append(dup)

    calls = []
    for gene, gene_alleles in alleles.items():
        for a in gene_alleles:
            calls.append((gene, a['allele'], _normalize_rs(a['rs'])))

    missing = [(g, l, r) for g, l, r in calls if r not in rs_map]

    if missing:
        print("\n  SELF-VERIFY FAILED — mismatch table (pipeline stopped):")
        print("  " + "-" * 60)
        for gene, label, rsid in missing:
            print(f"  MISSING   rs{rsid}  called as {gene} {label} — no record carries RS={rsid}")
        print(f"  ({no_rs_count} records without RS=, {no_alt_count} with ALT='.')")
        sys.exit(1)

    ambiguous = [(g, l, r) for g, l, r in calls if r in conflict_by_rs]

    print(f"  Harvested {len(rs_map)} unique rsIDs from {len(pgx_variants)} pharmacogene records")
    print(f"  ({no_rs_count} without RS=, {no_alt_count} with ALT='.', {exact_dups} exact duplicates).")
    print(f"  {len(calls)} called alleles verified; {len(ambiguous)} rsIDs ambiguous (documented, not fatal):")
    print("  " + "-" * 60)
    for gene, label, rsid in calls:
        e = rs_map[rsid]
        print(f"  {gene:<8} {label:<10} rs{rsid:<12} {e['chrom']}:{e['pos']} {e['ref']}>{e['alt']}")
        for dup in conflict_by_rs.get(rsid, []):
            print(f"           ambiguous: also {dup['chrom']}:{dup['pos']} {dup['ref']}>{dup['alt']}")
    print("  " + "-" * 60)
    print("  SELF-VERIFY OK — every called rsID is backed by at least one real record;")
    print(f"  {len(ambiguous)} rsIDs share records with other alleles (dbSNP merge artifact, documented).")