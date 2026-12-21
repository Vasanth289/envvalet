# Security policy

## Reporting a vulnerability

Please **don't open a public issue** for a security problem. Report it privately through GitHub: on this repository, go to **Security → Report a vulnerability**. You'll get a reply within 7 days.

Examples of what counts: any way a envvalet tool returns a secret value or part of one, a way to make envvalet write a value it should refuse, or a crash that shows file contents.

## What envvalet protects against

envvalet stops secret values from reaching the model **when the agent reads secrets files through envvalet's tools**. Values are masked, writes can't contain secrets, and fingerprints can't be reversed without a key stored only on your machine.

## What it doesn't protect against

- An agent reading the file another way: its built-in file reader, or shell commands such as `cat .env`. envvalet tells agents not to, but can't enforce it. Use your agent's permission settings to deny those reads.
- Secrets already in the environment of the agent's process (`printenv`).
- Secrets you paste into the chat yourself.
- A deliberately malicious agent. envvalet prevents *accidental* exposure. An agent set on getting a secret could, for example, write a file of guesses and compare fingerprints to find a weak password; but such an agent could usually just run `cat .env`. Use strong secrets and your agent's permission settings.
- Text in comments that doesn't look like `KEY=value` or a known token format, e.g. `# the password is hunter2`.
- Unusual ways of passing a secret in a shell rc file, e.g. a short password as a plain argument to a command envvalet doesn't know (`mytool login hunter2`), or a key whose name doesn't suggest a secret. Keep secrets in `.env` files, where every value is masked.
- Files envvalet doesn't support. It refuses them rather than show them, but other tools may not.
