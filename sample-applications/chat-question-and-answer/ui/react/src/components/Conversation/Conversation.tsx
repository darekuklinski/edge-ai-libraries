// Copyright (C) 2024 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { ChangeEvent, KeyboardEvent, useEffect, useRef, useState } from 'react'
import styleClasses from "../../styles/components/conversation.module.scss"
import {
  ActionIcon,
  Anchor,
  Badge,
  Button,
  Checkbox,
  Divider,
  FileInput,
  Group,
  Loader,
  Select,
  Stack,
  Text,
  Textarea,
  Tooltip,
  rem,
} from '@mantine/core'
import { IconArrowRight, IconPaperclip, IconX } from '@tabler/icons-react'
import {
  conversationSelector,
  doConversation,
  newConversation,
  fetchModelName,
  fetchAvailableModels,
  setConversationModel,
  fetchInitialFiles,
  uploadFile,
} from '../../redux/Conversation/ConversationSlice'
import { ConversationMessage } from '../Message/conversationMessage'
import { useAppDispatch, useAppSelector } from '../../redux/store'
import { File as DataSourceFile, Message, MessageRole } from '../../redux/Conversation/Conversation'
import { extractOriginalFilename, getCurrentTimeStamp, uuidv4 } from '../../utils/util'
import { useDisclosure } from '@mantine/hooks'
import DataSource from '../Drawer/DataSource'
import { ConversationSideBar } from './ConversationSideBar'
import { notifications } from '@mantine/notifications'
import { MAX_FILE_SIZE, plainAcceptedFormat } from '../../utils/constant'
import client from '../../utils/client'
import { PREFERENCES_URL } from '../../config'


type ConversationProps = {
  title:string
  canReadModels?: boolean
  canExecuteModels?: boolean
  canReadWeb?: boolean
}

const Conversation = ({ canReadModels = true, canExecuteModels = true, canReadWeb = true }: ConversationProps) => {
  const [prompt, setPrompt] = useState<string>("")
  const [allowWeb, setAllowWeb] = useState(false)
  const [showThinking, setShowThinking] = useState(false)
  const [attachmentPickerOpened, setAttachmentPickerOpened] = useState(false)
  const [localFile, setLocalFile] = useState<globalThis.File | null>(null)
  const [pendingAttachments, setPendingAttachments] = useState<DataSourceFile[]>([])
  const [fileListLoading, setFileListLoading] = useState(false)
  const [fileListError, setFileListError] = useState("")
  const [modelSelectionPending, setModelSelectionPending] = useState(false)
  const [draftModelId, setDraftModelId] = useState<string | null>(null)
  const promptInputRef = useRef<HTMLTextAreaElement>(null)
  const [fileUploadOpened, { close: closeFileUpload }] = useDisclosure(false);

  const {
    conversations,
    onGoingResults,
    selectedConversationId,
    modelName,
    models,
    isGenerating,
    files,
    isUploading,
    isWaitingForFirstToken,
  } = useAppSelector(conversationSelector)
  const dispatch = useAppDispatch();
  const selectedConversation = conversations.find((x) => x.conversationId === selectedConversationId)
  const hasLLMResponse = selectedConversation?.Messages.some(
    (message) => message.role === MessageRole.Assistant,
  ) ?? false;
  const isAnyConversationWaitingForFirstToken = Object.values(isWaitingForFirstToken).some(Boolean)

  const selectedModel = canReadModels ? (
    models.find((model) => model.id === (selectedConversation ? selectedConversation.modelId : draftModelId)) ??
    models.find((model) => model.is_default)) : undefined;
  const displayedModelName = selectedModel?.display_name ?? modelName;
  const LLM_MODEL_URL = `https://huggingface.co/${selectedModel?.model_name ?? modelName}`;

  const scrollViewport = useRef<HTMLDivElement>(null)

  const toSend = "Enter"

  // Fetch model name
  useEffect(() => {
    if (canReadModels) {
      dispatch(fetchModelName(undefined));
      dispatch(fetchAvailableModels());
    }
  }, [dispatch, canReadModels]);

  // Load user preferences including thinking display preference
  useEffect(() => {
    const loadPreferences = async () => {
      try {
        const response = await client.get<{ show_thinking_process: boolean }>(PREFERENCES_URL);
        setShowThinking(response.data.show_thinking_process);
      } catch (error) {
        console.error("Failed to load user preferences:", error);
      }
    };
    void loadPreferences();
  }, []);

  useEffect(() => {
    setAllowWeb(false);
  }, [selectedConversationId]);

  // Check if we have any LLM responses to show model name
  useEffect(() => {
    if (!attachmentPickerOpened) {
      return
    }
    setFileListLoading(true)
    setFileListError("")
    void dispatch(fetchInitialFiles())
      .unwrap()
      .catch(() => setFileListError("Could not load the indexed files. Try again."))
      .finally(() => setFileListLoading(false))
  }, [attachmentPickerOpened, dispatch])


  const sameFile = (left: DataSourceFile, right: DataSourceFile) =>
    left.file_name === right.file_name && left.bucket_name === right.bucket_name

  const handleSubmit = async () => {
    if (!canExecuteModels || !prompt.trim() || isUploading || modelSelectionPending) {
      return
    }

    const newConversationId = selectedConversationId ? undefined : uuidv4()
    if (newConversationId && selectedModel) {
      setModelSelectionPending(true)
      try {
        await dispatch(setConversationModel({
          conversationId: newConversationId,
          modelId: selectedModel.id,
        })).unwrap()
      } catch (error: unknown) {
        notifications.show({
          color: "red",
          title: "Model selection could not be saved",
          message: error instanceof Error ? error.message : "Please try again.",
        })
        setModelSelectionPending(false)
        return
      }
      setModelSelectionPending(false)
    }

    const userPrompt: Message = {
      role: MessageRole.User,
      content: prompt,
      time: getCurrentTimeStamp(),
      attachments: pendingAttachments,
    };
    const submittedAttachments = [...pendingAttachments]
    const submission = dispatch(doConversation({
      conversationId: selectedConversationId,
      newConversationId,
      modelId: newConversationId ? selectedModel?.id : undefined,
      userPrompt,
      attachments: submittedAttachments,
      allowWeb,
    }))
    setPendingAttachments((current) =>
      current.filter((file) => !submittedAttachments.some((submitted) => sameFile(file, submitted))),
    )
    void submission.unwrap().catch(() => {
      setPendingAttachments((current) => [
        ...current,
        ...submittedAttachments.filter(
          (submitted) => !current.some((file) => sameFile(file, submitted)),
        ),
      ])
    })
    setAttachmentPickerOpened(false)
    setPrompt("")
    setAllowWeb(false)
  }

  const scrollToBottom = () => {
    scrollViewport.current!.scrollTo({ top: scrollViewport.current!.scrollHeight })
  }

  useEffect(() => {
    scrollToBottom()
  }, [onGoingResults?.[selectedConversationId], selectedConversation?.Messages])

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!event.shiftKey && event.key === toSend) {
      event.preventDefault()
      handleSubmit()
    }
  }


  const handleNewConversation = () => {
    setDraftModelId(null)
    setAllowWeb(false)
    dispatch(newConversation())
  }

  const handleModelChange = (modelId: string | null) => {
    if (!modelId || selectedConversation?.Messages.length) {
      return;
    }
    if (!selectedConversationId) {
      setDraftModelId(modelId);
      return;
    }
    setModelSelectionPending(true);
    void dispatch(setConversationModel({
      conversationId: selectedConversationId,
      modelId,
    })).unwrap().catch((error: unknown) => {
      notifications.show({
        color: "red",
        title: "Model selection could not be saved",
        message: error instanceof Error ? error.message : "Please try again.",
      });
    }).finally(() => setModelSelectionPending(false));
  }

  const handleChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    setPrompt(event.currentTarget.value)
  }

  const handleAttachmentPickerChange = (opened: boolean) => {
    setAttachmentPickerOpened(opened)
  }

  const handleUploadAndAttach = async () => {
    if (!localFile) {
      return
    }

    if (localFile.size > MAX_FILE_SIZE * 1024 * 1024) {
      notifications.show({
        color: "red",
        title: "File size exceeded",
        message: `Choose a file smaller than ${MAX_FILE_SIZE} MB.`,
      })
      setLocalFile(null)
      return
    }

    try {
      const response = await dispatch(uploadFile({ file: localFile })).unwrap()
      const uploadedFiles = response.files
      if (!uploadedFiles?.length) {
        throw new Error("The upload completed, but DataPrep did not return the indexed file identifier.")
      }

      setPendingAttachments((current) => [
        ...current,
        ...uploadedFiles.filter(
          (uploaded) => !current.some((file) => sameFile(file, uploaded)),
        ),
      ])
      setLocalFile(null)
      dispatch(fetchInitialFiles())
    } catch (error) {
      const message = error instanceof Error ? error.message : "The file could not be attached."
      notifications.show({ color: "red", message })
    }
  }

  const toggleLibraryAttachment = (file: DataSourceFile, checked: boolean) => {
    setPendingAttachments((current) => {
      if (checked) {
        return current.some((attachment) => sameFile(attachment, file))
          ? current
          : [...current, file]
      }
      return current.filter((attachment) => !sameFile(attachment, file))
    })
  }
  return (
    <div className={styleClasses.conversationWrapper}>
      <ConversationSideBar onNewConversation={handleNewConversation} />
      <div className={styleClasses.conversationContent}>
        <div className={styleClasses.conversationContentMessages}>
          <div className={styleClasses.historyContainer} ref={scrollViewport}>

            {!selectedConversation && (
              <div className={styleClasses.emptyState}>
                <div className={styleClasses.emptyStateTitle}>
                  What are you working on?
                </div>

                <div className={styleClasses.emptyStateSubtitle}>
                  Ask a question to get started
                </div>
              </div>
            )}

            {selectedConversation?.Messages.map((message, index: number) => {
              return (
                <ConversationMessage
                  key={`${message.role}_${message.time}_${index}`}
                  date={message.time * 1000}
                  human={message.role == MessageRole.User}
                  message={message.content}
                  responseTimeMs={message.responseTimeMs}
                  attachments={message.attachments}
                  thinkingBlocks={message.thinkingBlocks}
                  showThinking={message.role === MessageRole.Assistant && showThinking}
                />
              )
            })}

            {/* Show ongoing AI response with blinking indicator inline with streaming text */}
            {(isGenerating[selectedConversationId] || onGoingResults?.[selectedConversationId]) && (
              <ConversationMessage
                key={`ongoing_${selectedConversationId}`}
                date={Date.now()}
                human={false}
                message={onGoingResults?.[selectedConversationId] || ""}
                showBlinkingIndicator={isGenerating[selectedConversationId]}
                thinkingBlocks={[]}
                showThinking={false}
              />
            )}

            {hasLLMResponse && (
              <div style={{ textAlign: 'right', paddingTop: '12px' }}>
                <Anchor href={LLM_MODEL_URL} target="_blank" size="xs" style={{ textDecoration: 'underline' }}>
                  {displayedModelName}
                </Anchor>
              </div>
            )}
          </div>

          <div className={styleClasses.conversationActions}>
            {canReadModels && (!selectedConversation || selectedConversation.Messages.length === 0) && models.length > 0 && (
              <Select
                label="Language model"
                aria-label="Language model"
                value={selectedModel?.id ?? null}
                data={models.map((model) => ({
                  value: model.id,
                  label: model.display_name,
                }))}
                onChange={handleModelChange}
                disabled={
                  modelSelectionPending ||
                  Boolean(isGenerating[selectedConversationId])
                }
                maw={320}
                mb="sm"
              />
            )}
            {canReadWeb && <Tooltip label="Allow and deny rules for URLs and search phrases can be configured in Settings → Web access." multiline w={280}>
              <Checkbox
                label="Allow web"
                checked={allowWeb}
                onChange={(event) => setAllowWeb(event.currentTarget.checked)}
                disabled={modelSelectionPending}
                mb="sm"
              />
            </Tooltip>}
            {!canExecuteModels && <Text size="sm" c="dimmed">You do not have permission to use models. Contact an administrator.</Text>}
            {pendingAttachments.length > 0 && (
              <Group gap="xs" mb="xs">
                {pendingAttachments.map((file) => (
                  <Badge
                    key={`${file.bucket_name}/${file.file_name}`}
                    variant="light"
                    rightSection={
                      <ActionIcon
                        size="xs"
                        variant="subtle"
                        aria-label={`Remove ${extractOriginalFilename(file.file_name)}`}
                        onClick={() => toggleLibraryAttachment(file, false)}
                      >
                        <IconX size={12} />
                      </ActionIcon>
                    }
                  >
                    {extractOriginalFilename(file.file_name)}
                  </Badge>
                ))}
              </Group>
            )}
            <Textarea
              classNames={{
                root: styleClasses.promptRoot,
                input: styleClasses.promptInput,
                section: styleClasses.promptSection,
              }}
              placeholder="Ask a question..."
              ref={promptInputRef}
              onKeyDown={handleKeyDown}
              onChange={handleChange}
              value={prompt}
              disabled={modelSelectionPending || !canExecuteModels}
              autosize
              minRows={1}
              maxRows={4}
              leftSectionWidth={42}
              leftSection={
                <div className={styleClasses.attachmentPickerAnchor}>
                    <ActionIcon
                      variant="subtle"
                      aria-label="Attach files"
                      title="Attach files"
                      aria-expanded={attachmentPickerOpened}
                      onClick={() => handleAttachmentPickerChange(!attachmentPickerOpened)}
                    >
                      <IconPaperclip style={{ width: rem(18), height: rem(18) }} stroke={1.5} />
                    </ActionIcon>
                  {attachmentPickerOpened && (
                  <div className={styleClasses.attachmentPicker} role="dialog" aria-label="Attach files">
                    <Stack gap="sm">
                      <Text size="sm" fw={600}>Attach files to this question</Text>
                      <FileInput
                        value={localFile}
                        onChange={setLocalFile}
                        accept={plainAcceptedFormat.join(",")}
                        placeholder="Choose a local file"
                        clearable
                      />
                      <Text size="xs" c="dimmed">PDF, TXT, or DOCX; maximum {MAX_FILE_SIZE} MB.</Text>
                      <Button
                        size="xs"
                        onClick={handleUploadAndAttach}
                        disabled={!localFile || isUploading || isAnyConversationWaitingForFirstToken}
                        loading={isUploading}
                      >
                        Upload and attach
                      </Button>
                      <Divider />
                      <Text size="xs" fw={600}>Or choose an indexed file</Text>
                      {fileListLoading ? (
                        <Loader size="sm" />
                      ) : fileListError ? (
                        <Text size="xs" c="red">{fileListError}</Text>
                      ) : files.length === 0 ? (
                        <Text size="xs" c="dimmed">No indexed files are available yet.</Text>
                      ) : (
                        <div className={styleClasses.attachmentFileList}>
                          <Stack gap="xs">
                            {files.map((file) => (
                              <Checkbox
                                key={`${file.bucket_name}/${file.file_name}`}
                                checked={pendingAttachments.some((attachment) => sameFile(attachment, file))}
                                onChange={(event) => toggleLibraryAttachment(file, event.currentTarget.checked)}
                                label={extractOriginalFilename(file.file_name)}
                              />
                            ))}
                          </Stack>
                        </div>
                      )}
                    </Stack>
                  </div>
                  )}
                </div>
              }
              rightSectionWidth={42}
              rightSection={
                <ActionIcon
                  className={styleClasses.sendButton}
                  onClick={() => void handleSubmit()}
                  disabled={!canExecuteModels || !prompt.trim() || isUploading || modelSelectionPending}
                  aria-label="Send question"
                  size={28}
                  radius={7}
                  variant="filled"
                >
                  <IconArrowRight style={{ width: rem(18), height: rem(18) }} stroke={1.5} />
                </ActionIcon>
              }
            />
          </div>
        </div>
      </div>
      <DataSource opened={fileUploadOpened} onClose={closeFileUpload} />
    </div >
  )
}
export default Conversation;
