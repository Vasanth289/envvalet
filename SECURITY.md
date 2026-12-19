# Security policy

## Reporting a vulnerability

Please **don't open a public issue** for a security problem. Report it privately through GitHub: on this repository, go to **Security → Report a vulnerability**. You'll get a reply within 7 days.

Examples of what counts: any way a keyhush tool returns a secret value or part of one, a way to make keyhush write a value it should refuse, or a crash that shows file contents.

## What keyhush protects against

keyhush stops secret values from reaching the model **when the agent reads secrets files through keyhush's tools**. Values are masked, writes can't contain secrets, and fingerprints can't be reversed without a key stored only on your machine.

## What it doesn't protect against

- An agent reading the file another way: its built-in file reader, or shell commands such as `cat .env`. keyhush tells agents not to, but can't enforce it. Use your agent's permission settings to deny those reads.
- Secrets already in the environment of the agent's process (`printenv`).
- Secrets you paste into the chat yourself.
- Files keyhush doesn't support. It refuses them rather than show them, but other tools may not.
