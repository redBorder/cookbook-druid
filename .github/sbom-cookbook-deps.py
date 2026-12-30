#!/usr/bin/env python3
"""Adds to the SPDX SBOM of a cookbook what the cookbook brings with it.

The RPM of a cookbook only carries its own Ruby code, so Syft finds no third-party
package in it. What the cookbook does bring is declared in the code: the cookbooks it
depends on (depends in metadata.rb) and the packages its recipes, providers and
resources install (dnf_package, yum_package, package). They are added as packages of
the SBOM with a DEPENDS_ON relationship from the cookbook. The RPMs are installed with
their latest version, so their version is NOASSERTION; each of them has its own SBOM.

Usage: sbom-cookbook-deps.py <sbom.spdx.json> [cookbook dir, default ./resources]
"""
import json
import os
import re
import sys

DEPENDS = re.compile(r"""^\s*depends\s+['"]([\w.-]+)['"](?:\s*,\s*['"]([^'"]+)['"])?""", re.M)
# dnf_package 'name' | %w[a b] | ['a', 'b'] | a variable (resolved in the same file)
PACKAGE = re.compile(r"""\b(?:dnf_package|yum_package|package)[ \t]*\(?[ \t]*(?:['"]([\w.+-]+)['"]|%w[\[(]([^\])]+)[\])]|\[([^\]]+)\]|([a-z_]\w*)\b)""")
STRINGS = re.compile(r"""['"]([\w.+-]+)['"]""")


def names_of(text, single, words, array, var):
    if single:
        return [single]
    if words:
        return words.split()
    if array:
        return STRINGS.findall(array)
    if var in ('do', 'end', 'if', 'unless', 'action'):
        return []
    found = []
    # var = 'name'  |  %w[a b].each do |var|  |  ['a', 'b'].each do |var|
    for m in re.finditer(r"""\b%s\s*=\s*['"]([\w.+-]+)['"]""" % re.escape(var), text):
        found.append(m.group(1))
    for m in re.finditer(r"""(?:%%w[\[(]([^\])]+)[\])]|\[([^\]]+)\])\s*\.each\s+do\s*\|\s*%s\s*\|""" % re.escape(var), text):
        found += m.group(1).split() if m.group(1) else STRINGS.findall(m.group(2))
    return found


def cookbook_deps(cdir):
    try:
        text = open(os.path.join(cdir, 'metadata.rb')).read()
    except OSError:
        return []
    return [(name, constraint or 'NOASSERTION') for name, constraint in DEPENDS.findall(text)]


def installed_packages(cdir):
    names = set()
    for sub in ('recipes', 'providers', 'resources', 'libraries'):
        for root, _, files in os.walk(os.path.join(cdir, sub)):
            for f in files:
                if not f.endswith('.rb'):
                    continue
                # without the comment lines
                text = re.sub(r'(?m)^[ \t]*#.*$', '', open(os.path.join(root, f), errors='replace').read())
                for single, words, array, var in PACKAGE.findall(text):
                    for name in names_of(text, single, words, array, var):
                        if name and '#{' not in name:
                            names.add(name)
    return sorted(names)


def spdx_id(kind, name):
    return 'SPDXRef-%s-%s' % (kind, re.sub(r'[^A-Za-z0-9.-]', '-', name))


def main(path, cdir):
    doc = json.load(open(path))
    packages = doc.setdefault('packages', [])
    relationships = doc.setdefault('relationships', [])
    described = [r['relatedSpdxElement'] for r in relationships
                 if r.get('spdxElementId') == 'SPDXRef-DOCUMENT' and r.get('relationshipType') == 'DESCRIBES']
    root = (doc.get('documentDescribes') or described or [None])[0]
    if root is None:
        sys.exit('%s: no root package (DESCRIBES)' % path)
    known = {p['SPDXID'] for p in packages}

    def add(kind, name, version, purl, comment):
        sid = spdx_id(kind, name)
        if sid in known:
            return
        known.add(sid)
        packages.append({
            'name': name,
            'SPDXID': sid,
            'versionInfo': version,
            'downloadLocation': 'NOASSERTION',
            'filesAnalyzed': False,
            'licenseConcluded': 'NOASSERTION',
            'licenseDeclared': 'NOASSERTION',
            'copyrightText': 'NOASSERTION',
            'externalRefs': [{'referenceCategory': 'PACKAGE-MANAGER', 'referenceType': 'purl', 'referenceLocator': purl}],
            'comment': comment,
        })
        relationships.append({'spdxElementId': root, 'relatedSpdxElement': sid, 'relationshipType': 'DEPENDS_ON'})

    deps = cookbook_deps(cdir)
    pkgs = installed_packages(cdir)
    for name, constraint in deps:
        add('Cookbook', name, constraint, 'pkg:generic/%s' % name, 'Chef cookbook dependency (metadata.rb)')
    for name in pkgs:
        add('RPM', name, 'NOASSERTION', 'pkg:rpm/redborder/%s' % name, 'Package installed by the cookbook')
    json.dump(doc, open(path, 'w'), indent=1)
    print('%s: %d cookbook dependencies, %d installed packages' % (path, len(deps), len(pkgs)))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'resources')
