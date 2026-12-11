// Copyright (C) 2024 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { PayloadAction, createSlice, createAsyncThunk } from "@reduxjs/toolkit";
import axios from "axios";
import { RootState } from "../store";
import { fetchEventSource } from "@microsoft/fetch-event-source";
import {
  Message,
  MessageRole,
  ConversationReducer,
  ConversationRequest,
  Conversation,
  ChatModel,
  File,
  FileUploadResponse,
  ThinkingBlock,
} from "./Conversation";
import { getCurrentTimeStamp, uuidv4, checkHealth } from "../../utils/util";
import { createAsyncThunkWrapper } from "../thunkUtil";
import client from "../../utils/client";
import { notifications } from "@mantine/notifications";
import {
  CHAT_QNA_URL,
  CONVERSATION_HISTORY_URL,
  DATA_PREP_URL,
  LINK_PREP_URL,
  MAX_TOKENS,
  MODEL_URL,
  MODELS_URL,
} from "../../config";

type ConversationHistoryResponse = {
  conversations: Conversation[];
};

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const getErrorMessage = (error: unknown): string =>
  error instanceof Error ? error.message : "An unknown error occurred";

const getErrorStatus = (error: unknown): number | undefined =>
  axios.isAxiosError(error) ? error.response?.status : undefined;

export const persistConversationHistory = (conversations: Conversation[]) =>
  client.put(
    CONVERSATION_HISTORY_URL,
    { conversations },
    { timeout: 15000 },
  );

export const restoreConversationHistory = createAsyncThunk(
  "conversation/restoreHistory",
  async (_, { dispatch }) => {
  const response = await client.get<ConversationHistoryResponse>(
    CONVERSATION_HISTORY_URL,
    { timeout: 15000 },
  );

  const conversations = response.data.conversations;
  dispatch(replaceConversations(conversations));
  return conversations;
  },
);


const initialState: ConversationReducer = {
  conversations: [],
  selectedConversationId: "",
  onGoingResults: {},
  modelName: "...",
  models: [],
  files: [],
  links: [],
  isGenerating: {},
  isWaitingForFirstToken: {},
  isUploading: false,
};

export const ConversationSlice = createSlice({
  name: "Conversation",
  initialState,
  reducers: {
    setOnGoingResultForConversation: (state, action: PayloadAction<{ conversationId: string; result: string }>) => {
      const { conversationId, result } = action.payload;
      state.onGoingResults[conversationId] = result;
    },
    clearOnGoingResultForConversation: (state, action: PayloadAction<string>) => {
      delete state.onGoingResults[action.payload];
    },
    addMessageToConversation: (state, action: PayloadAction<{ conversationId: string; message: Message }>) => {
      const { conversationId, message } = action.payload;
      const conversation = state.conversations.find((conv) => conv.conversationId === conversationId);
      conversation?.Messages?.push(message);
    },
    newConversation: (state) => {
      state.selectedConversationId = "";
      //allow multiple conversations to generate simultaneously by not clearing ongoing and generating state
    },
    createNewConversation: (state, action: PayloadAction<{
      title: string;
      id: string;
      message: Message;
      modelId?: string;
    }>) => {
      state.conversations.push({
        title: action.payload.title,
        conversationId: action.payload.id,
        modelId: action.payload.modelId,
        Messages: [action.payload.message],
      });
    },
    replaceConversations: (state, action: PayloadAction<Conversation[]>) => {
      state.conversations = action.payload;
      if (
        !action.payload.some(
          (conversation) =>
            conversation.conversationId === state.selectedConversationId,
        )
      ) {
        state.selectedConversationId =
          action.payload.at(-1)?.conversationId ?? "";
      }
    },
    clearConversations: (state) => {
      state.conversations = [];
      state.selectedConversationId = "";
      state.onGoingResults = {};
      state.isGenerating = {};
      state.isWaitingForFirstToken = {};
    },
    setSelectedConversationId: (state, action: PayloadAction<string>) => {
      state.selectedConversationId = action.payload;
    },
    deleteConversation: (state, action: PayloadAction<string>) => {
      const conversationId = action.payload;
      if (state.selectedConversationId === conversationId) {
        state.selectedConversationId = "";
      }
      // Clean up only the specific conversation's ongoing state
      delete state.onGoingResults[conversationId];
      delete state.isGenerating[conversationId];
      // Remove the conversation from the list
      state.conversations = state.conversations.filter(conv => conv.conversationId !== conversationId);
    },
    updateConversationTitle: (state, action: PayloadAction<{ id: string; updatedTitle: string }>) => {
      const { id, updatedTitle } = action.payload;
      const conversation = state.conversations.find(conv => conv.conversationId === id);
      if (conversation) {
        conversation.title = updatedTitle;
      }
    },
    setIsGenerating: (state, action: PayloadAction<{ conversationId: string; isGenerating: boolean }>) => {
      const { conversationId, isGenerating } = action.payload;
      if (isGenerating) {
        state.isGenerating[conversationId] = true;
      } else {
        delete state.isGenerating[conversationId];
      }
    },
    setIsWaitingForFirstToken: (state, action: PayloadAction<{ conversationId: string; isWaiting: boolean }>) => {
      const { conversationId, isWaiting } = action.payload;
      if (isWaiting) {
        state.isWaitingForFirstToken[conversationId] = true;
      } else {
        delete state.isWaitingForFirstToken[conversationId];
      }
    },
  },
  extraReducers(builder) {
    // File management
    builder.addCase(fetchInitialFiles.fulfilled, (state, action) => {
      state.files = action.payload.data;
    });
    builder.addCase(fetchInitialFiles.rejected, (state) => {
      state.files = [];
    });
    builder.addCase(uploadFile.pending, (state) => {
      state.isUploading = true;
    });
    builder.addCase(uploadFile.fulfilled, (state) => {
      state.isUploading = false;
      // Hide the loading notification first
      notifications.hide("upload-file");
      // Show a new success notification
      notifications.show({
        message: "File Uploaded Successfully",
        color: "green",
        autoClose: 3000,
      });
    });
    builder.addCase(uploadFile.rejected, (state) => {
      state.isUploading = false;
      // Hide the loading notification first
      notifications.hide("upload-file");
      // Show a new error notification
      notifications.show({
        color: "red",
        message: "Failed to Upload file",
        autoClose: 3000,
      });
    });
    builder.addCase(removeFile.fulfilled, (state, action) => {
      const index = state.files.findIndex(
        (file) => file.file_name === action.payload.fileName
      );
      if (index !== -1) {
        state.files.splice(index, 1);
      }
      notifications.show({
        message: "File deleted successfully",
        color: "green",
      });
    });
    builder.addCase(removeFile.rejected, () => {
      notifications.show({
        color: "red",
        message: "Failed to delete file",
      });
    });
    builder.addCase(removeAllFiles.fulfilled, (state) => {
      state.files = [];
      notifications.show({
        message: "All files deleted successfully",
        color: "green",
      });
    });
    builder.addCase(removeAllFiles.rejected, () => {
      notifications.show({
        color: "red",
        message: "Failed to delete all files",
      });
    });

    // Link management
    builder.addCase(fetchInitialLinks.fulfilled, (state, action) => {
      state.links = action.payload.data;
    });
    builder.addCase(fetchInitialLinks.rejected, (state) => {
      state.links = [];
    });
    builder.addCase(submitDataSourceURL.pending, (state) => {
      state.isUploading = true;
    });
    builder.addCase(submitDataSourceURL.fulfilled, (state) => {
      state.isUploading = false;
      // Hide the loading notification first
      notifications.hide("submit-url");
      // Show a new success notification
      notifications.show({
        message: "URLs submitted successfully",
        color: "green",
        autoClose: 3000,
      });
    });
    builder.addCase(submitDataSourceURL.rejected, (state) => {
      state.isUploading = false;
      // Hide the loading notification first
      notifications.hide("submit-url");
      // Show a new error notification
      notifications.show({
        message: "Failed to submit URLs",
        color: "red",
        autoClose: 3000,
      });
    });
    builder.addCase(removeLink.fulfilled, (state, action) => {
      const index = state.links.findIndex(
        (link) => link === action.payload.linkName
      );
      if (index !== -1) {
        state.links.splice(index, 1);
      }
      notifications.show({
        message: "Link deleted successfully",
        color: "green",
      });
    });
    builder.addCase(removeLink.rejected, () => {
      notifications.show({
        color: "red",
        message: "Failed to delete link",
      });
    });
    builder.addCase(removeAllLinks.fulfilled, (state) => {
      state.links = [];
      notifications.show({
        message: "All links deleted successfully",
        color: "green",
      });
    });
    builder.addCase(removeAllLinks.rejected, () => {
      notifications.show({
        color: "red",
        message: "Failed to delete all links",
      });
    });

    // Model name
    builder.addCase(fetchModelName.fulfilled, (state, action) => {
      state.modelName = action.payload;
    });
    builder.addCase(fetchModelName.rejected, (state) => {
      state.modelName = "Unknown Model";
    });
    builder.addCase(fetchAvailableModels.fulfilled, (state, action) => {
      state.models = action.payload;
    });
    builder.addCase(fetchAvailableModels.rejected, (_state, action) => {
      notifications.show({
        color: "red",
        title: "Available models could not be loaded",
        message: action.error.message ?? "The model catalog is unavailable.",
      });
    });
    builder.addCase(setConversationModel.fulfilled, (state, action) => {
      const conversation = state.conversations.find(
        (item) => item.conversationId === action.payload.conversationId,
      );
      if (conversation) {
        conversation.modelId = action.payload.modelId;
      }
    });
  },
});

export const fetchModelName = createAsyncThunkWrapper(
  "conversation/fetchModelName",
  async () => {
    const response = await client.get(MODEL_URL);
    console.log("Fetched model name:", response);
    return response.data.llm_model || "Unknown Model";
  },
);

export const fetchAvailableModels = createAsyncThunk(
  "conversation/fetchAvailableModels",
  async () => {
    const response = await client.get<{ models: ChatModel[] }>(MODELS_URL);
    return response.data.models;
  },
);

export const setConversationModel = createAsyncThunk(
  "conversation/setConversationModel",
  async ({
    conversationId,
    modelId,
  }: {
    conversationId: string;
    modelId: string;
  }) => {
    await client.put(
      `${CONVERSATION_HISTORY_URL}/${encodeURIComponent(conversationId)}/model`,
      { model_id: modelId },
    );
    return { conversationId, modelId };
  },
);

export const fetchInitialFiles = createAsyncThunk(
  'conversation/fetchInitialFiles',
  async (_, { rejectWithValue }) => {
    try {
      const response = await client.get(DATA_PREP_URL);
      if (response.status === 200) {
        const rawFiles: File[] = response.data;
        const validFiles: File[] = rawFiles.filter(
          (file) => file.file_name && file.bucket_name,
        );
        return { data: validFiles, status: response.status };
      } else {
        return rejectWithValue({
          message: response.data.message || 'Failed to fetch files',
          status: response.status,
        });
      }
    } catch (error: unknown) {
      const status = getErrorStatus(error);
      if (status === 404) {
        return { data: [] as File[], status: 404 };
      }
      return rejectWithValue({
        message: getErrorMessage(error),
        status: status || 500,
      });
    }
  },
);

export const fetchInitialLinks = createAsyncThunk(
  'conversation/fetchInitialLinks',
  async (_, { rejectWithValue }) => {
    try {
      const response = await client.get(LINK_PREP_URL);
      if (response.status === 200) {
        return { data: response.data, status: response.status };
      } else {
        return rejectWithValue({
          message: response.data.message || 'Failed to fetch links',
          status: response.status,
        });
      }
    } catch (error: unknown) {
      return rejectWithValue({
        message: getErrorMessage(error),
        status: 500,
      });
    }
  },
);

export const removeFile = createAsyncThunk(
  'conversation/removeFile',
  async (
    {
      fileName,
      bucketName,
      deleteAll = false,
    }: { fileName: string; bucketName: string; deleteAll?: boolean },
    { rejectWithValue },
  ) => {
    try {
      const response = await client.delete(
        `${DATA_PREP_URL}?bucket_name=${bucketName}&file_name=${encodeURIComponent(fileName)}&delete_all=${deleteAll}`,
      );

      if (response.status >= 200 && response.status <= 204) {
        return {
          status: response.status,
          message: response.statusText.toLowerCase(),
          fileName,
        };
      } else {
        return rejectWithValue({
          status: response.status,
          message: response.data.message || 'File deletion failed',
        });
      }
    } catch (error: unknown) {
      return rejectWithValue({
        status: 500,
        message: getErrorMessage(error),
      });
    }
  },
);

export const removeAllFiles = createAsyncThunk(
  'conversation/removeAllFiles',
  async (
    {
      bucketName,
      deleteAll = true,
    }: { bucketName: string; deleteAll?: boolean },
    { rejectWithValue },
  ) => {
    try {
      const response = await client.delete(
        `${DATA_PREP_URL}?bucket_name=${bucketName}&delete_all=${deleteAll}`,
      );

      if (response.status >= 200 && response.status <= 204) {
        return { status: response.status, files: [] as File[] };
      } else {
        return rejectWithValue({
          status: response.status,
          message: response.data.message || 'Delete failed',
        });
      }
    } catch (error: unknown) {
      return rejectWithValue({
        status: 500,
        message: getErrorMessage(error),
      });
    }
  },
);

export const removeLink = createAsyncThunk(
  'conversation/removeLink',
  async (
    { linkName, deleteAll = false }: { linkName: string; deleteAll?: boolean },
    { rejectWithValue },
  ) => {
    try {
      const response = await client.delete(
        `${LINK_PREP_URL}?url=${encodeURIComponent(linkName)}&delete_all=${deleteAll}`,
      );

      if (response.status >= 200 && response.status <= 204) {
        return {
          status: response.status,
          message: response.statusText.toLowerCase(),
          linkName,
        };
      } else {
        return rejectWithValue({
          status: response.status,
          message: response.data.message || 'Link deletion failed',
        });
      }
    } catch (error: unknown) {
      return rejectWithValue({
        status: 500,
        message: getErrorMessage(error),
      });
    }
  },
);

export const removeAllLinks = createAsyncThunk(
  'conversation/removeAllLinks',
  async (
    { deleteAll = true }: { deleteAll?: boolean },
    { rejectWithValue },
  ) => {
    try {
      const response = await client.delete(
        `${LINK_PREP_URL}?delete_all=${deleteAll}`,
      );

      if (response.status >= 200 && response.status <= 204) {
        return { status: response.status, links: [] as string[] };
      } else {
        return rejectWithValue({
          status: response.status,
          message: response.data.message || 'Delete failed',
        });
      }
    } catch (error: unknown) {
      return rejectWithValue({
        status: 500,
        message: getErrorMessage(error),
      });
    }
  },
);

export const submitDataSourceURL = createAsyncThunkWrapper(
  "conversation/submitDataSourceURL",
  async ({ link_list }: { link_list: string[] }) => {
    notifications.show({
      id: "submit-url",
      message: "Submitting URLs...",
      loading: true,
    });
    const response = await client.post(LINK_PREP_URL, link_list);
    return response.data;
  },
);

export const uploadFile = createAsyncThunkWrapper<FileUploadResponse, { file: globalThis.File }>(
  "conversation/uploadFile",
  async ({ file }) => {
    const body = new FormData();
    body.append("files", file);

    notifications.show({
      id: "upload-file",
      message: "Uploading File...",
      loading: true,
    });
    const response = await client.post(DATA_PREP_URL, body);
    return response.data;
  },
);
export const {
  setOnGoingResultForConversation,
  clearOnGoingResultForConversation,
  newConversation,
  addMessageToConversation,
  setSelectedConversationId,
  createNewConversation,
  replaceConversations,
  clearConversations,
  deleteConversation,
  updateConversationTitle,
  setIsGenerating,
  setIsWaitingForFirstToken,
} = ConversationSlice.actions;

export const conversationSelector = (state: RootState) => ({
  conversations: state.conversationReducer.conversations,
  selectedConversationId: state.conversationReducer.selectedConversationId,
  onGoingResults: state.conversationReducer.onGoingResults,
  modelName: state.conversationReducer.modelName,
  models: state.conversationReducer.models,
  files: state.conversationReducer.files,
  links: state.conversationReducer.links,
  isGenerating: state.conversationReducer.isGenerating,
  isWaitingForFirstToken: state.conversationReducer.isWaitingForFirstToken,
  isUploading: state.conversationReducer.isUploading,
});
export default ConversationSlice.reducer;

export const doConversation = createAsyncThunk(
  "conversation/doConversation",
  async (conversationRequest: ConversationRequest, { dispatch, getState }) => {
    const { conversationId, userPrompt } = conversationRequest;
    let selectedConversation;
    let activeConversationId: string;

    if (!conversationId) {
      // New conversation
      const id = conversationRequest.newConversationId ?? uuidv4();
      activeConversationId = id;
      const state = getState() as RootState;
      const modelId = conversationRequest.modelId ?? state.conversationReducer.models.find(
        (model) => model.is_default,
      )?.id;

      // First set the selected conversation ID
      dispatch(setSelectedConversationId(id));

      // Then create the new conversation
      dispatch(
        createNewConversation({
          title: userPrompt.content,
          id,
          message: userPrompt,
          modelId,
        })
      );

      selectedConversation = {
        conversationId: id,
        Messages: [userPrompt],
        modelId,
      };
    } else {
      activeConversationId = conversationId;
      dispatch(addMessageToConversation({
        conversationId: activeConversationId,
        message: userPrompt
      }));
      const state = getState() as RootState;
      selectedConversation = state.conversationReducer.conversations.find(
        (x) => x.conversationId === conversationId
      );
    }

    // Prepare messages array for backend (role, content only)
    const conversation_messages = selectedConversation?.Messages.map(msg => ({
      role: msg.role,
      content: msg.content
    })) || [];

    const body = {
      conversation_messages,
      max_tokens: MAX_TOKENS ?? 512,
      attachments: conversationRequest.attachments ?? [],
      conversation_id: activeConversationId,
      allow_web: conversationRequest.allowWeb ?? false,
    };

    // Set generating state - user has submitted, waiting for AI to start responding
    dispatch(setIsGenerating({ conversationId: activeConversationId, isGenerating: true }));
    // Set waiting for first token state - critical resource usage period
    dispatch(setIsWaitingForFirstToken({ conversationId: activeConversationId, isWaiting: true }));

    let responseTimeMs: number | undefined;
    let result = "";
    let firstTokenReceived = false;
    const thinkingBlocks: ThinkingBlock[] = [];
    try {
      await fetchEventSource(CHAT_QNA_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
        openWhenHidden: true,
        async onopen(response) {
          if (response.ok) {
            const contentType = response.headers.get("content-type");
            console.log("Chat stream opened:", response.status, contentType);
            return;
          }

          const errorBody: unknown = await response.json().catch(() => undefined);

          console.error("Chat request failed:", response.status, response.statusText, errorBody);

          const errorDetails = isRecord(errorBody) ? errorBody : {};
          const nestedError = isRecord(errorDetails.error) ? errorDetails.error : {};
          const errorMessage =
            (typeof nestedError.message === "string" && nestedError.message) ||
            (typeof errorDetails.message === "string" && errorDetails.message) ||
            (typeof errorDetails.detail === "string" && errorDetails.detail) ||
            `${response.status} ${response.statusText}`;

          throw new Error(errorMessage);
        },
        onmessage(msg) {
          if (msg?.data != "[DONE]") {
            try {
              // Check for thinking blocks first
              if (msg.data.includes("__THINKING__")) {
                try {
                  const thinkingMatch = msg.data.match(/__THINKING__(.+)/);
                  if (thinkingMatch && thinkingMatch[1]) {
                    const thinkingData = JSON.parse(thinkingMatch[1]);
                    if (thinkingData.type === "thinking" && thinkingData.data) {
                      thinkingBlocks.push({
                        type: thinkingData.data.thinking_type,
                        title: thinkingData.data.title,
                        details: thinkingData.data.details,
                        metadata: thinkingData.data.metadata || {},
                      });
                    }
                  }
                } catch (e) {
                  console.error("Failed to parse thinking block:", e);
                }
                return;
              }
              
              // Keep blinking indicator active throughout streaming - it will stop in onclose() once streaming ends
              const parsedMetadata = tryParseResponseMetadata(msg.data);

              if (parsedMetadata?.error) {
                throw new Error(parsedMetadata.error);
              }
              if (parsedMetadata?.finished) {
                responseTimeMs = parsedMetadata.response_time_ms;
                return;
              }

              const match = msg.data.match(/b'([^']*)'/);
              if (match && match[1] != "</s>") {
                const extractedText = match[1];

                // Check for the presence of \x hexadecimal
                if (extractedText.includes("\\x")) {
                  // Decode Chinese (or other non-ASCII characters)
                  const decodedText = decodeEscapedBytes(extractedText);
                  result += decodedText;
                } else {
                  result += extractedText;
                }
              } else if (!match) {
                // Return data without pattern
                result += msg?.data;
              }
              // Store back result if it is not null
              if (result) {
                // Clear waiting for first token state when we get the first meaningful content
                if (!firstTokenReceived) {
                  dispatch(setIsWaitingForFirstToken({ conversationId: activeConversationId, isWaiting: false }));
                  firstTokenReceived = true;
                }

                dispatch(setOnGoingResultForConversation({
                  conversationId: activeConversationId,
                  result
                }));
              }
            } catch (e) {
              console.log("something wrong in msg", e);
              throw e;
            }
          }
        },
        onerror(err) {
          console.log("error", err);
          dispatch(clearOnGoingResultForConversation(activeConversationId));
          dispatch(setIsGenerating({ conversationId: activeConversationId, isGenerating: false }));
          dispatch(setIsWaitingForFirstToken({ conversationId: activeConversationId, isWaiting: false }));

          (async () => {
            const healthStatus = await checkHealth();
            const errorMessage = healthStatus.status !== 200
              ? healthStatus.message
              : err.message || 'Could not connect to backend at this moment';

            notifications.show({
              color: "red",
              message: errorMessage,
              autoClose: 5000,
            });
          })();

          throw err;
        },
        onclose() {
          dispatch(clearOnGoingResultForConversation(activeConversationId));
          dispatch(setIsGenerating({ conversationId: activeConversationId, isGenerating: false }));
          dispatch(setIsWaitingForFirstToken({ conversationId: activeConversationId, isWaiting: false }));

          dispatch(
            addMessageToConversation({
              conversationId: activeConversationId,
              message: {
                role: MessageRole.Assistant,
                content: result,
                time: getCurrentTimeStamp(),
                responseTimeMs,
                thinkingBlocks,
              }
            })
          );
        },
      });
    } catch (err) {
      console.log(err);
    }
  }
);

// decode \x hexadecimal encoding
function decodeEscapedBytes(str: string): string {
  // Convert the byte portion separated by \x into a byte array and decode it into a UTF-8 string
  const byteArray: number[] = str
    .split("\\x")
    .slice(1)
    .map((byte: string) => parseInt(byte, 16));
  return new TextDecoder("utf-8").decode(new Uint8Array(byteArray));
}

function tryParseResponseMetadata(data: string): { response_time_ms?: number; finished?: boolean; error?: string } | null {
  try {
    const parsed = JSON.parse(data);

    if (typeof parsed === "object" && parsed !== null && ("finished" in parsed || typeof parsed.error === "string")) {
      return parsed;
    }

    return null;
  } catch {
    return null;
  }
}