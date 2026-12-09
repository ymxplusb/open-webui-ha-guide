# Guide completion (OP #1074) — common rules for every guide agent

Goal (James): he will REBUILD EVERYTHING BY HAND from the install guide. Anything we configured that is not written down as a step he can type is a gap.

Generator: C:/Users/labadmin/Scripts/owui-ha/guide-src/ — gen1.py (section(), step(num, title, why, codes, check, nv, note, comment), variables table, PPSM), gen2.py, gen3.py (assembles; execs s13_15_p5.py and s22_datalake.py), output C:/Users/labadmin/Scripts/html-guides/openwebui-ha-install-guide.html via `python gen3.py` from that dir. Read gen1.py first to learn the helpers. Write ONLY your own new module (name given in your brief). Do not edit other modules; the integrator wires yours into gen3.py and numbers it. Use section numbers in the range given in your brief.

Each step: one-line why; exact commands / full file contents in code blocks (path on host, owner, mode); a Check line with what you should see; nv=False only when an out/ report or your own read-only inspection proves the step exists exactly like that on the live system; secrets ONLY as <placeholders> + the Vault path that holds them. Lab values as the worked example, generic enough to repeat elsewhere.

Read-only on live hosts (SSH `ssh -n -i ~/.ssh/claude_admin claude_admin@<ip>`, sudo -n for reading). Never print secret values; when exporting configs, scrub every secret-looking value and replace with <secret: vault path#field>. Private scratch: C:/Users/labadmin/Scripts/owui-ha/scratch/<your-name>/ (clean up). Evidence: C:/Users/labadmin/Scripts/owui-ha/out/*.md, configs/**, BUILD-PLAN.md, memory C:/Users/labadmin/.claude/projects/C--Users-labadmin/memory (grep project-open-webui-chat, kali, mcp, etc.).
Return: sections/steps written, nv counts, gaps you could not document and why.
