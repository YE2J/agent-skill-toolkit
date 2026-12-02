# Landing staged skill writes (approval queue triage)

Use when `skills.write_approval: true` and skill proposals sit in `~/.hermes/pending/skills/`, or when an approval "did nothing".

## 1. Inventory

```bash
python3 -c "
import json,glob,os,datetime
for f in sorted(glob.glob('~/.hermes/pending/skills/*.json')):
    d=json.load(open(f))
    print(os.path.basename(f)[:-5], datetime.datetime.fromtimestamp(d['created_at']).strftime('%m-%d %H:%M'), d.get('summary','')[:70])"
```

## 2. Classify every op against the current disk

For each op resolve the target file (default tree first, then <private-backup-mirror>, then profile copies) and apply this table:

| verdict | condition | meaning |
|---|---|---|
| `APPLY` | `old_string in cur` **and** `new_string not in cur` | will land cleanly |
| `DUP` | `new_string in cur` (full string, not a prefix) | already on disk — reject the proposal, applying duplicates it |
| `ANCHOR-MISS` | `old_string not in cur` | **fails the whole batch** — the anchor drifted; re-stage only the still-valid ops |
| `CREATE` | `write_file` / `create` target absent | net-new, safe |
| `EXISTS` | write target present | would overwrite — decide deliberately |

The headings of an op are not evidence of its verdict: read `old_string` / `new_string` and match exactly. A proposal can carry a *draft* of a section that a later, richer proposal already replaced — that is a DUP even though the headings differ, and approving it inserts a second, staler copy of the same section.

## 3. Produce the user-facing block

Approvals are the user's keystrokes; hand them one copy-paste block, one line per id, each with a one-line reason. Order matters when a proposal depends on another (e.g. one adds `related_skills: [new-skill]`, another creates `new-skill`) — list the dependency first and say so.

```
/skills approve <id1>   # <one-line reason>
/skills approve <id2>   # <one-line reason>
/skills reject  <id3>   # <one-line reason: duplicate of id1 / superseded by approved <idX>>
```

For proposals that would fail or duplicate, do **not** ask the user to approve them as-is: reject them and re-stage a clean proposal containing only the valid ops (keep the original JSON as `.bak-<reason>`).

## 4. After approval

1. Confirm content with `grep -c '<unique new phrase>'` in the default copy.
2. Enumerate every copy and hash-group them; two different hashes mean drift:

   ```bash
   find ~/.hermes -path '*/skills/*/<skill>/SKILL.md' | while read f; do
     printf '%s %s\n' "$(md5 -q "$f" | cut -c1-8)" "${f#~/.hermes/}"; done | sort
   ```

3. Sync default → <private-backup-mirror> → profiles, backing up first. **Preserve redaction:** <private-backup-mirror> copies may hold `<REDACTED>` where the default copy still has a placeholder token; copying the default over it re-introduces the literal. Diff first and keep the redacted line.
4. If a copy is *newer* than the default (mtime), diff before overwriting — the edit may have been made on the copy side and never propagated back.
5. Move consumed/archived JSONs out of `pending/skills/` so the next inventory is honest (they are not auto-deleted when the replay is done by hand).

## 4b. Applying a proposal agent-side (when the user authorized it)

The slash command `/skills approve <id>` is the normal path. But when the user has
explicitly said "apply it" / "推进" / "批准" for a **specific** proposal in the
conversation, the agent can land it directly by importing the same function the
slash handler calls — it is **not** a read-only dry run: it performs the write.

```bash
cd ~/.hermes/hermes-agent && ~/.hermes/hermes-agent/venv/bin/python3 - <<'PY'
import json, sys
sys.path.insert(0, '.')
from tools.skill_manager_tool import apply_skill_pending
d = json.load(open('~/.hermes/pending/skills/<ID>.json'))
print(apply_skill_pending(d['payload'])[:900])
PY
```

Use the **repo venv** (`~/.hermes/hermes-agent/venv/bin/python3`), not the cron
venv: the module imports `ruamel.yaml`, which the cron venv does not carry
(`ModuleNotFoundError: No module named 'ruamel'`). Importing from the wrong
interpreter is the failure mode, not the write itself.

The pending JSON's `payload` is the **replayable** form of the proposal: edit
`payload.operations[*].content` in the file and re-run to fix a validator
rejection without restaging. Then archive the consumed JSON:

```bash
mv ~/.hermes/pending/skills/<ID>.json ~/.hermes/pending/skills/<ID>.json.applied-<YYYYMMDD>
```

After a successful apply, **still verify by content** (`grep -c '<unique new
phrase>'`) — a `{"success": true}` from the replay is the tool's report, not
proof the file on disk has the new text.

### What the replay's error message tells you

The replay returns the validator message verbatim. Two shapes seen in practice:

- `Description is N chars — new skills must fit the 60-char system-prompt budget`
  → shorten the frontmatter `description` to one trigger sentence + one behaviour
  sentence; the detail belongs in the body. Also add `author` / `license` /
  `metadata.hermes.{tags,related_skills}` — the linter flags their absence as
  warnings even though the validator does not require them.
- `Skill '<name>' not found in active profile 'default'` → a `patch` proposal was
  replayed before its `create` landed. Apply the create first, then the patch;
  order matters and a batch only rolls back within itself.

## 5. Validator walls that present as "approval failed"

| wall | message fragment | fix |
|---|---|---|
| SKILL.md too large | `content is N characters (limit: 100,000)` | move a section to `references/` and leave a summary + pointer, then re-stage |
| new-skill description too long | `new skills must fit the 60-char system-prompt budget` | shorten to one trigger sentence + one behaviour sentence (period-terminated); body keeps the detail |
| anchor drifted | `old_string not found` / `batch aborted` | re-stage against the current text; check whether a later proposal already landed the same content |

All three abort the **whole batch**. A skill sitting at ~99% of the 100k limit cannot accept any addition — treat "near the limit" as a defect to fix before adding content, not as a reason to hand-edit around the tool.
