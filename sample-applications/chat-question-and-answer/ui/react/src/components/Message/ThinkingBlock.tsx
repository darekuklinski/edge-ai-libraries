// Copyright (C) 2025 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { useId, useState } from "react"
import { Badge, Box, Group, Text, ThemeIcon, UnstyledButton } from "@mantine/core"
import { IconChevronRight, IconBrain } from "@tabler/icons-react"
import { ThinkingBlock as ThinkingBlockType } from "../../redux/Conversation/Conversation"
import style from "./ThinkingBlock.module.scss"

export interface ThinkingBlockComponentProps {
  thinkingBlock: ThinkingBlockType
}

export function ThinkingBlockComponent({ thinkingBlock }: ThinkingBlockComponentProps) {
  const [expanded, setExpanded] = useState(false)
  const detailsId = useId()

  const getTypeColor = (type: string): string => {
    switch (type) {
      case "reasoning":
        return "blue"
      case "retrieval":
        return "green"
      case "reranking":
        return "cyan"
      case "web_search":
        return "violet"
      default:
        return "gray"
    }
  }

  const getTypeIcon = (): React.ReactNode => {
    return <IconBrain size={16} />
  }

  return (
    <Box className={style.thinkingBlockContainer}>
      <UnstyledButton
        className={style.thinkingBlockHeader}
        aria-expanded={expanded}
        aria-controls={detailsId}
        onClick={() => setExpanded(!expanded)}
      >
        <Group gap="xs" wrap="nowrap">
          <ThemeIcon
            variant="light"
            color={getTypeColor(thinkingBlock.type)}
            size="sm"
            className={`${style.expandIcon} ${expanded ? style.expanded : ""}`}
          >
            <IconChevronRight size={14} />
          </ThemeIcon>

          <Badge
            size="sm"
            variant="light"
            color={getTypeColor(thinkingBlock.type)}
            leftSection={getTypeIcon()}
          >
            {thinkingBlock.type}
          </Badge>

          <Text size="sm" fw={500} flex={1}>
            {thinkingBlock.title}
          </Text>

          {thinkingBlock.metadata && Object.keys(thinkingBlock.metadata).length > 0 && (
            <Text size="xs" c="dimmed">
              {Object.entries(thinkingBlock.metadata)
                .map(([key, value]) => `${key}: ${value}`)
                .join(" · ")}
            </Text>
          )}
        </Group>
      </UnstyledButton>

      {expanded && (
        <div
          id={detailsId}
          className={style.thinkingBlockContent}
          role="region"
          aria-label={`${thinkingBlock.title} details`}
        >
          <Text size="sm" c="dimmed" style={{ whiteSpace: "pre-wrap", fontFamily: "monospace" }}>
            {thinkingBlock.details}
          </Text>
        </div>
      )}
    </Box>
  )
}
