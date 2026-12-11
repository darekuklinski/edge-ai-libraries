# Agent guidance for ChatQnA

## Local development environment

- The user states that this ChatQnA environment is development-only and isolated: its containers and endpoints are not production services, and no one else uses this host or these endpoints.
- You may create or remove containers needed for ChatQnA development. Before removal, verify the exact project container and its mounts; preserve user data and do not use broad or recursive filesystem deletion.
- Keep changes within the repository. Do not modify files or configuration outside repositories, and do not install untrusted packages with `dnf`.

## Environment secrets

- The user states that the local `sample-applications/chat-question-and-answer/.env` contains development-only values and will not be delivered with the codebase. Do not read out, log, document, or copy values from it into tracked files, tests, or responses.
- Keep secret values blank in `.env.example`. If local development requires a value, generate a fresh development value that meets the application's requirements and put it only in the local `.env`.
- When a local development secret needs rotation, generate a replacement and update the local environment without waiting for user confirmation. Real users/operators provision production secrets independently; never assume a development value is suitable for production.
