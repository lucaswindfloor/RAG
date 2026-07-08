"""Quick script to display chunking results."""
import json
import os
import sys

target = sys.argv[1] if len(sys.argv) > 1 else '183821'
files = sorted([f for f in os.listdir('data/chunks') if target in f])

if not files:
    print(f"No files found with '{target}'")
    sys.exit(1)

filepath = os.path.join('data/chunks', files[0])
data = json.load(open(filepath, encoding='utf-8'))

print(f"File: {files[0]}")
print(f"Stats: {json.dumps(data['statistics'], indent=2)}")
print(f"Parameters: {data['metadata']['parameters']}")
print()

for c in data['chunks']:
    idx = c['index']
    chars = c['char_count']
    headings = ' > '.join(c['headings'])
    text = c['text']
    # Show first 150 chars of text
    preview = text[:150].replace('\n', '\\n')
    if len(text) > 150:
        preview += '...'
    
    print(f"[{idx:2d}] {chars:4d} chars | {headings}")
    print(f"     {preview}")
    print()
