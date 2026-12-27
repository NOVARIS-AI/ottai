# Security

Ottai runs commands on your computer. Treat access to it like access to your account.

- Actions that change things ask first. `--yes` removes that protection; use it only in throwaway environments.
- The web link contains a secret token. `--new-token` replaces it.
- `--lan` without `--cert` sends everything, including the token, unencrypted. Use trusted networks or a tunnel.
- `--sandbox` covers shell commands and Blender only, not MCP servers or hooks.
- Web pages, repositories, installed skills and MCP results can contain instructions aimed at the model. Read what you approve.

This project has had no independent security review.
