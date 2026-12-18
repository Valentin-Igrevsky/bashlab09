"""Normalize actual scanner artifacts and render an escaped, standalone HTML report."""
import argparse
import html
import json
from collections import Counter
from pathlib import Path


NAMES = {
    'Semgrep': 'semgrep-report.json', 'Checkov': 'checkov-report.json',
    'Dependency-Check': 'dependency-check-report.json', 'Trivy': 'trivy-report.json',
    'ZAP': 'zap-report.json',
}


def normalize(source, data):
    rows = []
    def add(identifier, severity, target, title, description='', fix='', score='', origin=''):
        rows.append(dict(source=source, id=str(identifier), severity=str(severity).upper(),
                         target=str(target), title=str(title), description=str(description),
                         fix=str(fix), score=score, origin=origin))
    if source == 'Semgrep':
        if data.get('errors'):
            raise ValueError(f'Semgrep analysis errors: {data["errors"]}')
        for item in data['results']:
            extra = item['extra']
            add(item['check_id'], {'ERROR': 'HIGH', 'WARNING': 'MEDIUM'}.get(extra['severity'], extra['severity']),
                f'{item["path"]}:{item["start"]["line"]}', extra['message'],
                json.dumps(extra.get('metadata', {}), ensure_ascii=False))
    elif source == 'Checkov':
        for report in data if isinstance(data, list) else [data]:
            for item in report.get('results', {}).get('failed_checks', []):
                add(item['check_id'], 'MEDIUM', f'{item["file_path"]}:{item.get("file_line_range", [])}', item['check_name'])
    elif source == 'Dependency-Check':
        for dep in data['dependencies']:
            for item in dep.get('vulnerabilities', []):
                cvss = item.get('cvssv4', item.get('cvssv3', item.get('cvssv2', {})))
                add(item['name'], item.get('severity', 'UNKNOWN'), dep['fileName'], item['name'],
                    item.get('description', ''), score=cvss.get('baseScore', ''), origin=dep.get('filePath', ''))
    elif source == 'Trivy':
        for result in data.get('Results', []):
            for item in result.get('Vulnerabilities', []):
                add(item['VulnerabilityID'], item['Severity'],
                    f'{result["Target"]}: {item["PkgName"]}@{item["InstalledVersion"]}',
                    item.get('Title', item['VulnerabilityID']), item.get('Description', ''),
                    item.get('FixedVersion', ''), origin=result.get('Class', '') + '/' + result.get('Type', ''))
    elif source == 'ZAP':
        for site in data['site']:
            for item in site['alerts']:
                for instance in item['instances']:
                    add(item['pluginid'], item['riskdesc'].split(' (')[0],
                        instance['uri'] + (' [' + instance['param'] + ']' if instance.get('param') else ''),
                        item['name'], item.get('desc', ''), item.get('solution', ''))
    return rows


def merge(input_dir):
    findings, scans = [], []
    for source, name in NAMES.items():
        matches = sorted(input_dir.rglob(name))
        if not matches:
            scans.append(dict(source=source, status='MISSING', count=None))
            continue
        if len(matches) != 1:
            raise ValueError(f'Ambiguous {source} reports: {matches}')
        data = json.loads(matches[0].read_text())
        rows = normalize(source, data)
        findings.extend(rows)
        scans.append(dict(source=source, status='PRESENT', count=len(rows)))
    return dict(scans=scans, findings=findings)


def render(report):
    esc = lambda value: html.escape(str(value), quote=True)
    sections = []
    for scan in report['scans']:
        entries = [r for r in report['findings'] if r['source'] == scan['source']]
        header = f'<h2>{esc(scan["source"])} — {esc(scan["status"])}</h2>'
        if scan['status'] == 'MISSING':
            sections.append(header + '<p>Report missing; no zero-findings claim is made.</p>')
            continue
        summary = ', '.join(f'{key}: {value}' for key, value in sorted(Counter(r['severity'] for r in entries).items())) or 'No findings in this report'
        rows = ''.join('<tr>' + ''.join('<td>' + esc(item[key]) + '</td>' for key in ('id', 'severity', 'target', 'title', 'description', 'fix', 'score', 'origin')) + '</tr>' for item in entries)
        sections.append(header + f'<p>{esc(summary)}</p><table><thead><tr><th>ID</th><th>Severity</th><th>Target</th><th>Title</th><th>Description</th><th>Fix</th><th>CVSS</th><th>Origin</th></tr></thead><tbody>{rows}</tbody></table>')
    return '<!doctype html><html lang="en"><meta charset="utf-8"><title>Lab09 Unified Security Report</title><style>body{font:15px system-ui;margin:2rem}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:.4rem;vertical-align:top;overflow-wrap:anywhere}th{background:#eee}td:nth-child(5){max-width:36rem}</style><h1>Lab09 — Unified Security Report</h1><p>Counts represent scanner findings, not deduplicated vulnerabilities. ZAP counts instances. Missing reports are explicit.</p>' + ''.join(sections) + '</html>'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, default=Path('pipeline/artifacts'))
    parser.add_argument('--output', type=Path, default=Path('pipeline/unified-report.html'))
    args = parser.parse_args()
    report = merge(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(report))
    args.output.with_suffix('.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report['scans'], indent=2))


if __name__ == '__main__':
    main()
