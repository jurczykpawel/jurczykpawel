#!/usr/bin/env python3
"""Zbiera statystyki commitów agentów AI ze wszystkich repo pod ROOT -> data.json (same agregaty).

Użycie: collect.py [--root DIR ...] [--since YYYY-MM-DD] [--out data.json]
Dedup po hashu commita (worktree i klony tego samego repo liczą się raz).
Agent = trailer Co-Authored-By (Claude/Codex/inni) lub autor-bot. Reszta = bez oznaczenia (człowiek albo agent bez trailera).
Linie z `git numstat` w 3 koszykach: kod / dokumenty i dane (md, json, csv...) / wygenerowane (lockfile, dist, snapshoty...).
"""
import argparse, json, re, subprocess, sys, os
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

GENERATED = re.compile(r'(^|/)(node_modules|dist|build|\.next|vendor|Pods|DerivedData)/|'
                   r'(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb?|Cargo\.lock|Package\.resolved|poetry\.lock|go\.sum)$|'
                   r'\.(min\.js|map|svg|png|jpe?g|gif|webp|mp4|mov|pdf|woff2?|ttf|ico|lock|snap)$|'
                       r'(^|/)(__generated__|__snapshots__|generated|gen|\.turbo|coverage|\.expo)/|'
                       r'\.(generated|g)\.[a-z]+$|\.pb\.go$|_pb2\.py$|database\.types\.ts$|(^|/)openapi.*\.json$')
DOCS = re.compile(r'\.(md|mdx|txt|json|jsonl|csv|tsv|srt|vtt|xml|ya?ml|toml|ini|rst)$', re.I)
SEP = '\x1e'

def sh(args, cwd):
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, errors='replace').stdout

def find_repos(roots):
    seen = {}
    for root in roots:
        for p in sorted(Path(root).glob('*')):
            if (p / '.git').exists():
                cd = sh(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], p).strip()
                if cd and cd not in seen:
                    seen[cd] = p
    return list(seen.values())

def visibility(repo):
    """public/private. Brak remote GitHub = private."""
    url = sh(['git', 'remote', 'get-url', 'origin'], repo).strip()
    m = re.search(r'github\.com[:/]([^/]+/[^/.]+?)(\.git)?$', url)
    if not m: return 'private'
    r = subprocess.run(['gh', 'repo', 'view', m.group(1), '--json', 'isPrivate', '-q', '.isPrivate'],
                       capture_output=True, text=True).stdout.strip()
    return 'public' if r == 'false' else 'private'

def classify(authors, trailer):
    """-> (rodzina, model) albo ('Bez oznaczenia', '')"""
    t = trailer.lower()
    m = re.search(r'(claude [a-z]+ [\d.]+|claude [a-z]+)', t)
    if m:
        return 'Claude', re.sub(r'\s*\(.*', '', m.group(1)).title()
    if 'codex' in t:
        m = re.search(r'codex[ \w.-]*?(?= <|$)', t)
        return 'Codex', (m.group(0).strip().title() if m else 'Codex')
    if 'dependabot' in t or 'dependabot' in authors.lower():
        return 'Boty', 'Dependabot'
    if authors.endswith('[bot]') or 'agent' in authors.lower():
        return 'Boty', authors
    return 'Bez oznaczenia', ''

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', action='append')
    ap.add_argument('--since', default=(date.today() - timedelta(days=183)).isoformat())
    ap.add_argument('--out', default=str(Path(__file__).with_name('data.json')))
    a = ap.parse_args()
    roots = a.root or [str(Path.home() / 'workspace/projects'), str(Path.home() / 'workspace/vault'), str(Path.home() / 'workspace/scripts')]
    repos = find_repos([r for r in roots if Path(r).exists()])
    # vault/ i scripts/ to same repo-rodzic? traktuj każdy podany katalog jako repo, jeśli sam ma .git
    for r in roots:
        if (Path(r) / '.git').exists():
            cd = sh(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], r).strip()
            if all(sh(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], x).strip() != cd for x in repos):
                repos.append(Path(r))
    seen, agg = set(), defaultdict(lambda: [0] * 7)
    for repo in repos:
        vis = visibility(repo)
        print(repo.name, vis, file=sys.stderr, flush=True)
        partial = sh(['git', 'config', '--get', 'remote.origin.promisor'], repo).strip() == 'true'
        if partial: print('  partial clone: tylko commity, bez linii', file=sys.stderr)
        out = sh(['git', 'log', '--all', f'--since={a.since}', *([] if partial else ['--numstat', '--no-renames']),
                  f'--format={SEP}%H|%an|%as|%(trailers:key=Co-Authored-By,valueonly,separator=;)'], repo)
        for block in out.split(SEP)[1:]:
            head, *rest = block.split('\n')
            h, au, d, tr = (head.split('|', 3) + ['', '', '', ''])[:4]
            if h in seen: continue
            seen.add(h)
            ad = de = ga = gd = oa = od = 0
            for ln in rest:
                p = ln.split('\t')
                if len(p) == 3 and p[0].isdigit() and p[1].isdigit():
                    if GENERATED.search(p[2]): ga += int(p[0]); gd += int(p[1])
                    elif DOCS.search(p[2]): oa += int(p[0]); od += int(p[1])
                    else: ad += int(p[0]); de += int(p[1])
            fam, model = classify(au, tr)
            k = (d, vis, fam, model)
            v = agg[k]; v[0] += 1; v[1] += ad; v[2] += de; v[3] += oa; v[4] += od; v[5] += ga; v[6] += gd
    rows = [[d, vi, f, m, *v] for (d, vi, f, m), v in sorted(agg.items())]
    Path(a.out).write_text(json.dumps({
        'generated': date.today().isoformat(), 'since': a.since, 'repos': len(repos),
        'cols': ['date', 'visibility', 'family', 'model', 'commits', 'added', 'deleted', 'doc_added', 'doc_deleted', 'gen_added', 'gen_deleted'], 'rows': rows}, ensure_ascii=False, separators=(',', ':')))
    print(f'{len(seen)} commitów, {len(repos)} repo, {len(rows)} wierszy -> {a.out}', file=sys.stderr)

if __name__ == '__main__':
    main()
