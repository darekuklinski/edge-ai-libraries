# How It Works

The Chat Question & Answer (Chat Q&A) sample application is a RAG based chatbot pipeline that allows developers to customize and deploy the sample application in an on-prem environment and on their private documents without compromising on the accuracy of the responses. The application is built on a modular microservices approach using popular [LangChain framework](https://www.langchain.com/). This page provides a technical overview of the application’s architecture, components, and extensibility.

## Purpose

The Chat Q&A sample application is designed to:

- Demonstrate how Intel Edge AI catalog of inference microservices can be used to quickly build and deploy on Intel Edge AI systems portfolio.
- Serve as a blueprint for building similar scalable and modular solutions that can be deployed on Intel Edge AI systems.
- Showcase how popular frameworks like LangChain can be used to quickly implement a sample application and deploy the same on Intel Edge AI systems.
- Showcase the competitiveness of Intel Edge AI systems to address varied deployment scenario requirements (edge to cloud).
- Provide reference sample microservices for capabilities like document ingestion and UI front end that reduces the effort to customize the application.

## Detailed Architecture

The Chat Q&A application is a combination of the core LangChain application logic that implements the Chat Q&A pipeline and the set of microservices that implements the salient blocks of a RAG based Chat Q&A application. The figure below illustrates the setup. The Chat Q&A UI communicates with the Chat Q&A backend application. The LLM, Reranker, and Embedding microservices are provided as part of Intel Edge AI inference microservices catalog supporting a rich set of open-source models that can be downloaded from popular model hubs like [Hugging Face OpenVINO](https://huggingface.co/OpenVINO). The document ingestion microservice provides capability to ingest popular document types, convert it into embedding space, and store it in the VectorDB. A copy of the document can also be saved to the object store.

### Technical Architecture Diagram

![Technical Architecture Diagram](./_assets/TEAI_ChatQnA_Arch.png)
**Figure 1**: Detailed Architecture of the Chat Q&A sample application

### Application Flow

1. **Input Sources**:
   - **Documents**: The document ingestion microservice supports processing files in multiple formats, including .pdf, .txt, and .docx.

   - **Web pages (PoC)**: Contents of accessible web pages can also be parsed and used as input for the RAG pipeline.

     For live retrieval, check **Allow web** for the message. Read access can retrieve public HTTPS pages generally; per-account **Settings → Web access** deny rules can block matching URLs or search phrases. Existing allow rules no longer limit reading. Search queries are sent to the configured read-only MCP search tool (`WEB_MCP_SERVER_URL` and `WEB_MCP_SEARCH_TOOL`), or Bing when no MCP endpoint is configured. The selected MCP tool must declare `readOnlyHint=true`, accept a string `query` argument, and return structured `results`, `items`, `webPages`, or `organic_results` containing `url`/`link` values (or text containing HTTPS URLs); set `WEB_MCP_AUTH_TOKEN` when Bearer authentication is required. MCP annotations are hints, so configure only a trusted server and a genuinely read-only search tool. Do not include sensitive information in search queries. Only returned URLs that pass the existing public-address and HTTPS checks are fetched through the local bounded GET-only page fetcher. Retrieved page content is untrusted and may include prompt-injection instructions; it is not executed as code or used to invoke tools. Existing rules are treated as read rules. Write rules are stored separately for future use and do not affect reading or enable web writing.

     The page fetcher makes unauthenticated GET requests to public HTTPS addresses only, pins resolved IPs, does not follow redirects, and rejects URLs with credentials, query strings, or fragments. It does not execute JavaScript, fill forms, or send form data. Remote sites can still implement side effects for GET requests. Pages added through Data Source are indexed separately and may be stale.

     > **Note**: URL-based ingestion is currently implemented as a proof of concept (PoC). This application works best with non–JavaScript-heavy pages (e.g., Wikipedia, blogs, news sites) that render most of their content directly in HTML. JavaScript-heavy pages (e.g., social media platforms, single-page applications) load content dynamically via JavaScript, so their raw HTML often lacks useful text. The current implementation only parses raw HTML and does not execute JavaScript, so such pages may return incomplete or inaccurate results and should be avoided or handled separately.

     > Sometimes, even certain static Wikipedia pages may not yield meaningful content, as the current HTML-to-text conversion can extract navigation menus or metadata instead of the main article body. Since URL processing is primarily a proof of concept, it can be extended based on specific use cases by enhancing the document-ingestion microservice capabilities.

2. **Create the context**
   - **Upload input documents and web links**: The UI microservice allows the developer to interact with the Chat Q&A backend. It provides the interface to upload the documents and weblinks on which the RAG pipeline will be executed. The documents are uploaded and stored in an S3-compatible object store (RustFS in Docker Compose, MinIO in Helm).
   - **Convert to embeddings space**: The Chat Q&A backend microservice creates the embeddings out of the uploaded documents and web pages using the document ingestion microservice. The Embeddings microservice is used to create the embeddings. The embeddings are stored in a vector database. PGVector is used in the sample application.
3. **Chat flow**
   - **Ask a query**: The UI microservice provides prompt window in which the query is asked.
   - **Chat history management**: The application maintains conversation history, allowing users to:
     - Continue conversations across sessions
     - View and manage multiple conversation threads
     - Switch between conversations and access previous questions and responses for context
   - **Accounts**: Before first use, configure `CHATQNA_ADMIN_PASSWORD` in Compose `.env` or provide the Helm Secret named by `global.adminPasswordSecretName` with a `password` entry. This securely provisions the default `admin` account during first authentication when the database has not already been initialized. It does not reset an existing account's password when a deployment reuses its PostgreSQL volume. Until setup is complete, login and account creation are disabled and return a generic service setup error. After setup, public sign-up creates standard accounts only. Administrators can use Settings → Admin to create admin accounts and promote or downgrade existing accounts; only administrators can remove installed OVMS models from the server and database. Password hashes, account groups, sessions, and each user's conversation history are stored in PostgreSQL. The UI uses an HTTP-only session cookie and displays the signed-in username in the header; use its menu to log out. Passwords must be 8–128 characters when creating an account or changing a password.

### Account groups and administrator tasks

In **Settings → Account → Profile**, users can optionally save or clear their
first name, surname, and email address. These details are stored in PostgreSQL
with the account and are accessible through the signed-in user's profile.
Use **Settings → Account → Password** to change the account password.

Chat Q&A has two account groups:

- **Standard**: the group assigned to every account created through the public
  sign-up form. Its model and web access depends on assigned access roles.
- **Admin**: can do everything a standard user can, and can open Settings →
  **Admin** to review accounts, promote or downgrade users, or create an
  administrator account. Admins can also remove installed OVMS models from
  Settings → **Models**.

The bootstrap `admin` account is assigned to the Admin group. The Admin tab is
only shown to administrators, but the backend independently authorizes every
administrative API request. At least one administrator must remain, and an
administrator cannot remove their own administrator privileges.

Administrators can create access roles and select their permissions in
**Settings → Admin → Access roles**, then assign or remove roles per user in
**Assign user roles**. Permissions are
combined across roles and stored in PostgreSQL. Administrators always have all
permissions; changing access roles cannot remove administrator privileges.
Existing users are assigned the initial **Standard** access role once, and new
accounts receive it automatically. Its initial permissions preserve existing
standard-user access; administrators can edit it or remove it from individual
users. Revoked access is enforced on the next backend request; refresh the UI
to update visible controls.

The permissions are `models.read` (list and select), `models.write` (change
defaults), `models.add` (request downloads), and `models.execute` (chat);
`system_prompt.read`, `system_prompt.write` (edit, set defaults, assign),
`system_prompt.add`, and `system_prompt.remove` (delete prompts or assignments);
and `web_access.read`, `web_access.add`, and `web_access.remove`. Enabling web
retrieval requires `web_access.read`. Web rules remain private to each account.
Model removal remains administrator-only. Grant the relevant read permission
alongside add/write/remove to manage items in Settings; the backend independently
enforces every action.

### Web Write access preparation

Web writing is **not implemented**: approval does not let the model send data,
submit forms, or take actions on websites. Read-only web access is unchanged.
For future use, users can complete their first name, surname, and email in
**Settings → Account → Profile**, then acknowledge the risks and request access
in **Account → Web Write access**. The submitted profile is recorded with the
request and shown to administrators. A denied or revoked user can request again.

Administrators review requests in **Settings → Admin → Web Write requests**.
Approval assigns a managed Web Write role without changing the user's other
roles; denial grants nothing. The managed permission cannot be added to custom
roles, and the managed role can be reassigned only after an approved request.
Administrators can remove the role through **Assign user roles**. The account
menu may need to be refreshed after a role change.

The database has a Web Write audit table and an administrator-only
**Web Write audit** view, currently empty because no write executor exists.
The audit foundation stores the account, model, destination, full request data,
time, and outcome; its contents may include sensitive information and are
included in database backups. Before enabling a future executor, it must verify
permission, enforce the write rules and implement the chosen authorization and destination safeguards,
persist the complete request before sending, fail closed if logging fails, and
record the outcome. A pending audit entry after a crash must be treated as an
unknown outcome, not proof that nothing was sent.

For automation, the authenticated API is rooted at `/v1/chatqna`. Sign in first
to receive the HTTP-only `chatqna_session` cookie. Public registration has no
role field and always creates a standard account:

```bash
curl -sS -o /dev/null -w 'HTTP %{http_code}\n' -c chatqna.cookies \
  -H 'Content-Type: application/json' \
  -d '{"username":"new-user","password":"replace-with-a-unique-password"}' \
  http://localhost:8100/v1/chatqna/auth/register
```

Use the browser sign-in flow or `/auth/login` to authenticate an existing
administrator. For example, sign in and save the session cookie with:

```bash
curl -sS -o /dev/null -w 'HTTP %{http_code}\n' -c admin.cookies \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"replace-with-the-admin-password"}' \
  http://localhost:8100/v1/chatqna/auth/login
```

Keep the cookie jar private. An administrator can list accounts,
promote an account, or create another administrator as follows:

```bash
curl -b admin.cookies http://localhost:8100/v1/chatqna/admin/users

curl -X PUT -b admin.cookies \
  -H 'Content-Type: application/json' \
  -d '{"role":"admin"}' \
  http://localhost:8100/v1/chatqna/admin/users/42/role

curl -X POST -b admin.cookies \
  -H 'Content-Type: application/json' \
  -d '{"username":"backup-admin","password":"replace-with-a-unique-password"}' \
  http://localhost:8100/v1/chatqna/admin/users
```

Replace user ID `42` with the ID returned by the user-list endpoint. To
downgrade an account, send `"role":"standard"` to the same role endpoint.

### Removing an installed model

From Settings → Models, select a model task to remove an installed model that is
not currently a task default. The confirmation removes the model files from
the shared OVMS model directory, its OVMS configuration references, and the
ChatQnA catalog record. Change the task default first if the model is currently
marked **Default**. In-progress, failed, non-OVMS, and otherwise uninstalled
entries cannot be removed through this action. Existing conversations that
referenced the removed model will no longer have that model selection.

The UI performs this operation through the authenticated
`DELETE /v1/chatqna/settings/models` endpoint:

```bash
curl -X DELETE -b admin.cookies \
  -H 'Content-Type: application/json' \
  -d '{"model_id":"MODEL_CATALOG_ID"}' \
  http://localhost:8100/v1/chatqna/settings/models
```

This is a destructive operation on shared model files. Back up or redownload a
model if it may be needed later.
   - **Execute the RAG AI pipeline**: The Chat Q&A backend microservice performs the following actions to generate the output response using the RAG pipeline.
      -   The query is converted into embedding space using the Embeddings microservice.
      - Semantic retrieval is done to fetch the relevant documents or data points from VectorDB. The reranker microservice ranks them in order of accuracy.
      - The retrieved documents and data points is used as part of the prompt to the LLM model and a response is generated using the LLM microservice which hosts the configured LLM model.
   - **Optional file attachments**: Use the paperclip beside the prompt to upload a local PDF, TXT, or DOCX file, or select a file already in the Data Source library. Uploaded files are added to that shared library and embedded by the document-ingestion service (maximum upload size: 100 MB). Retrieval for that question is limited to its selected files; if no file is attached, the application keeps its existing retrieval across the shared knowledge base. Retrieved text is included in the LLM prompt alongside the question and model knowledge.
4. **Output Generation**:
   - **Response**: The generated response from the LLM microservice is sent to the UI for display and consumption by the user.
   - **Observability dashboard**: If set up, the dashboard displays real-time logs, metrics, and traces providing a view of the performance, accuracy, and resource consumption by the application.

### OVMS model memory lifecycle (Compose)

The Compose OVMS deployment keeps the configured default LLM loaded and loads
the embedding and reranker models only when needed. Embeddings are leased while
ChatQnA retrieves context and while document ingestion embeds uploaded files or
URLs. The reranker is leased only when retrieval produced documents to rank.
Models are unloaded from RAM/VRAM after the last active operation finishes and
the configured idle period expires (5 minutes by default). A model's downloaded
weights and OVMS configuration remain on disk, so the next use reloads them
without downloading them again.

Concurrent requests share model leases, preventing one request from unloading a
model while another is using it. The first request after an idle eviction has
extra latency while OVMS reloads the model. Configure
`OVMS_MODEL_IDLE_SECONDS` in `.env` to change the idle period. This runtime
lifecycle is enabled by the Compose deployment scripts; Helm deployments keep
their chart-defined model-serving lifecycle.

OVMS uses a separate `config_active.json` in the Compose
`ovms-runtime-config` volume; `ovms/models/config_all.json` remains the
downloaded-model catalog. The OVMS model directory is mounted read-write for
model serving, while ChatQnA can update only the active configuration volume.
Avoid editing `config_active.json` manually while the services are running.

Conversation history is synchronized to the pgvector PostgreSQL database and restored after login. History is scoped to the account, not the browser. The Compose deployment stores PostgreSQL data in the `pgvector-data` named volume, which survives `docker compose down` and container recreation; `docker compose down -v` removes it. Chat messages are no longer persisted in browser localStorage.

### System prompts

Users with the corresponding system-prompt permissions can manage shared system
instructions in **Settings → System prompts**. Use **Prompts** to view, edit,
or set the fallback default, **Add prompt** to create one, and **Model and
family assignments** to assign prompts to an exact language model or a
model-family match. Exact model names take
precedence over family matches; family matches are case-insensitive substrings
of the model name, with the longest match winning. Unmatched models use the
default prompt. The initial catalog includes general, GPT, Qwen, Llama, and
Mistral prompts and can be changed without modifying application code.

Prompt changes apply to the next chat request, including existing conversations.
The instructions are sent as a system-role message; the model server applies
its own chat template. Deleting a prompt also removes its assignments; the
default must be changed before it can be deleted. Prompts and assignments are
stored in PostgreSQL and included in database backups. They are shared across
users, so do not put secrets in them.

### Hugging Face token exchange

Per-user Hugging Face tokens are stored encrypted in PostgreSQL and are never returned by the user-facing API. When an authenticated service requests a model download for a user, `model-download` authenticates to ChatQnA with `MODEL_DOWNLOAD_SERVICE_TOKEN`. ChatQnA encrypts the token with the separate `MODEL_DOWNLOAD_TOKEN_EXCHANGE_KEY`; only model-download decrypts it, in memory, for that request. The downloader rejects requests that specify a user credential without the service token.

Configure both values as high-entropy secrets shared only by the ChatQnA and model-download containers. In Compose, set them in `.env`; in Kubernetes, create the same `service-token` and `encryption-key` Secret entries for both deployments and configure the corresponding secret names. The Fernet exchange key must be generated once and kept stable. It is separate from `HF_TOKEN_ENCRYPTION_KEY`, which protects tokens at rest. The model-download exchange URL should resolve to the ChatQnA service over the private container/cluster network; the encrypted response protects the HF token in transit. Existing non-user-scoped downloads and startup-model configuration retain their current environment-token behavior.

Create an optional host-side database dump while the database is running:

```bash
./easy-deploy.sh backup
```

The dump is written to `backups/` by default (or to the directory passed after `backup`). It includes account records, sessions, vector data, and conversation history. The database stores password hashes rather than plaintext passwords. Compose enables `AUTH_COOKIE_SECURE=true` so session cookies are restricted to the HTTPS deployment. This sample does not include password reset or account recovery.

The application flow is illustrated in the flow diagram below. The diagram shows the API used and the data sharing protocol.
![Data flow diagram](./_assets/request.jpg)
**Figure 2:** Dataflow for the Chat Q&A sample application

## Key Components and Their Roles

1. **Intel Edge AI Inference microservices**:
   - **What it is**: Inference microservices are the LLM, Embeddings, and Reranker microservices that run the chosen models optimally on the hardware.
   - **How it's used**: Each of the microservices uses OpenAI APIs to support their functionality. The microservices are configured to use the required models and launched. The Chat Q&A backend accesses these microservices in the LangChain application which creates a RAG chain out of these microservices.
   - **Benefits**: The default configuration of these microservices as provided by the sample application is guaranteed to perform optimally for the chosen models and on the target deployment hardware. Standard OpenAI API ensures easy portability of different inference microservices.

2. **Document ingestion microservice**:
   - **What it is**: Document ingestion microservice provides capability to ingest contents from documents and web links, create the necessary context, and retrieve the right context based on user query.
   - **How it's used**: Document ingestion microservice provides a `documents` REST API endpoint that can be used to manage the contents. The Chat Q&A backend uses this API to access its capabilities.
   - **Benefits**: The core part of the document ingestion microservice is the vector handling capability which is optimized for target deployment hardware. Selection of the vectorDB is based on performance considerations. Rest of the document ingestion microservice can be treated as sample reference implementation.

3. **Chat Q&A backend microservice**:
   - **What it is**: The Chat Q&A backend microservice is a LangChain based implementation of the Chat Q&A RAG pipeline providing required handling of the user queries.
   - **How it’s used**: A `streamlog` REST API endpoint is provided which is used by the UI front end to send user queries and trigger the RAG pipeline.
   - **Benefits**: The microservice provides a reference of how LangChain framework is used to implement Chat Q&A using Intel Edge AI inference microservices.

4. **Chat Q&A UI**:
   - **What it is**: A reference front end providing an interface for users to interact with the Chat Q&A RAG pipeline.
   - **How it’s used**: The UI microservice runs on the deployed HW on a certain configured port. Accessing the specific URL allows users to use the UI. Signed-in users can open Settings from the username menu to change their password and manage models. The Models tab lists models found in the shared OVMS model directory, provides recommendations that can be downloaded or converted from Hugging Face, and lets users set task-specific defaults for LLM, embedding, and reranker models or assign a ready OVMS LLM as the context decision model. The Hugging Face token is managed in the Models tab; downloads for gated models stay disabled until a token is saved. When retrieved context exceeds four documents, the decision model selects at most four by returning validated document indices; its output cannot invoke tools or execute code. Download status and failure logs are available in the same tab.
   - **Benefits**: This microservice should be treated as a sample reference implementation.

5. **pgvector database**
   - **What it is**: PostgreSQL with the pgvector extension.
   - **How it's used**: It stores document embeddings and application account data. The Chat Q&A backend also maintains a model catalog (`chat_models`), each user's conversation-to-LLM selection (`chat_user_conversations`), and a SHA-256 digest plus encrypted Hugging Face token per account.
     Conversation history remains in its existing JSONB table for compatibility.
   - **Benefits**: Model metadata and per-conversation choices are persistent database records, separate from model weight files. Hugging Face tokens are not returned by the API; the digest supports one-way storage while the encrypted copy is reserved for future authenticated model downloads. Configure a stable `HF_TOKEN_ENCRYPTION_KEY` outside the database (for example via a secrets manager) and back it up securely; without it, tokens cannot be saved or decrypted. For Helm, create the Kubernetes Secret named by `global.huggingface.tokenEncryptionKeySecretName` with an `encryption-key` entry.
     The catalog stores model names, task, status, defaults, and artifact locations; model weights remain in the shared OVMS model directory. Per-conversation LLM selections are stored separately. Hugging Face tokens are not returned by the API; the digest supports one-way storage while the encrypted copy is used for authenticated model downloads. Configure a stable `HF_TOKEN_ENCRYPTION_KEY` outside the database (for example via a secrets manager) and back it up securely; without it, tokens cannot be saved or decrypted. For Helm, create the Kubernetes Secret named by `global.huggingface.tokenEncryptionKeySecretName` with an `encryption-key` entry. Model downloads also require the ChatQnA and model-download service credentials and token-exchange key to be configured; Compose users can set these in `.env`, while Helm users should configure the corresponding chart secrets.

6. **Metrics Manager microservice**
   - **What it is**:
   - **How it's used**:
   - **Benefits**:


## Extensibility

The Chat Q&A sample application is designed with modularity in mind, allowing developers to:

1. **Change inference microservices**:
   - The default option is OVMS for LLM and embeddings, and TEI for the reranker.
   - (*Deprecated effective 2025.2.0*) Use other model servers like vLLM with OpenVINO backend, and TGI to host LLM models.
   - Mandatory requirement is OpenAI API compliance. Note that other model servers are not guaranteed to provide same performance as default options.
2. **Load different LLM, Embedding, and Reranker models**:
   - Use different models from Hugging Face OpenVINO model hub or vLLM model hub. The models are passed as a parameter to corresponding model servers. (*vLLM support is deprecated effective 2025.2.0*)
3. **Use other GenAI frameworks like Haystack and LlamaIndex**:
   - Integrate the inference microservices into an application backend developed on other frameworks similar to the LangChain integration provided in this sample application.
4. **Deploy on diverse Intel target hardware and deployment scenarios**:
   - Follow the system requirements guidelines on the different options available.

## Next Steps

- [Get Started](./get-started.md)
- [Benchmarks](./benchmarks.md)