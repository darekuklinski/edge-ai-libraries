// Copyright (C) 2026 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { Badge, Button, Card, Group, SimpleGrid, Stack, Text, Title } from "@mantine/core";

export type ModelRecommendation = {
  modelName: string;
  title: string;
  role: string;
  task: "llm" | "embedding" | "reranker";
  device: "CPU" | "GPU";
  precision: "int4" | "int8";
  license: string;
  requiresHfToken: boolean;
  description: string;
};

type InstalledModel = {
  model_name: string;
  task: ModelRecommendation["task"];
  status: string;
};

const recommendations: ModelRecommendation[] = [
  {
    modelName: "Qwen/Qwen3-8B",
    title: "Qwen3 8B",
    role: "Chat and answer generation",
    task: "llm",
    device: "GPU",
    precision: "int4",
    license: "Apache-2.0",
    requiresHfToken: false,
    description: "Uses the Arc GPU with OpenVINO INT4. ChatQnA disables Qwen3's internal thinking output for clean responses while retrieval, web-search, and generation status blocks remain available.",
  },
  {
    modelName: "Qwen/Qwen3-1.7B",
    title: "Qwen3 1.7B",
    role: "Decision and context selection",
    task: "llm",
    device: "GPU",
    precision: "int4",
    license: "Apache-2.0",
    requiresHfToken: false,
    description: "A compact companion model for selecting relevant context. It is run with thinking disabled and its output is validated as document indices.",
  },
  {
    modelName: "BAAI/bge-base-en-v1.5",
    title: "BGE base English v1.5",
    role: "Embeddings",
    task: "embedding",
    device: "CPU",
    precision: "int8",
    license: "MIT",
    requiresHfToken: false,
    description: "Keeps embedding work on CPU to reserve GPU memory. It matches the current BGE base embedding family and 768-dimensional vectors.",
  },
  {
    modelName: "BAAI/bge-reranker-base",
    title: "BGE reranker base",
    role: "Reranking",
    task: "reranker",
    device: "CPU",
    precision: "int8",
    license: "MIT",
    requiresHfToken: false,
    description: "A compact reranker supported by OVMS. CPU placement leaves the Arc GPU available for generation and context selection.",
  },
  {
    modelName: "meta-llama/Llama-3.1-8B-Instruct",
    title: "Llama 3.1 8B (gated alternative)",
    role: "Optional chat model",
    task: "llm",
    device: "GPU",
    precision: "int4",
    license: "Llama 3.1 Community License",
    requiresHfToken: true,
    description: "Requires an HF token with access to the gated repository and accepted model terms. Saving a token alone does not grant model access.",
  },
];

type ModelRecommendationsTabProps = {
  models: InstalledModel[];
  hasHuggingFaceToken: boolean | null;
  canAdd: boolean;
  modelsLoading: boolean;
  isSubmitting: boolean;
  submittingModelName: string | null;
  onDownload: (recommendation: ModelRecommendation) => void;
};

export function ModelRecommendationsTab({
  models,
  hasHuggingFaceToken,
  canAdd,
  modelsLoading,
  isSubmitting,
  submittingModelName,
  onDownload,
}: ModelRecommendationsTabProps) {
  return (
    <Stack gap="md">
      <div>
        <Title order={3}>Model recommendations</Title>
        <Text c="dimmed" size="sm" mt="xs">
          Suggested split for this host: run the two language models on the Arc GPU and embeddings and reranking on the CPU.
          Changing the embedding default may require re-indexing existing documents.
        </Text>
      </div>
      <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">
        {recommendations.map((recommendation) => {
          const installed = models.find(
            (model) =>
              model.model_name === recommendation.modelName &&
              model.task === recommendation.task,
          );
          const tokenRequired = recommendation.requiresHfToken && hasHuggingFaceToken !== true;
          const disabled =
            !canAdd || modelsLoading || isSubmitting || Boolean(installed) || tokenRequired;
          const buttonLabel = installed
            ? installed.status === "ready" ? "Already installed" : "Request already submitted"
            : !canAdd
              ? "Download permission required"
              : tokenRequired
                ? hasHuggingFaceToken === false ? "Add HF token to download" : "Checking HF token…"
                : "Download";

          return (
            <Card key={recommendation.modelName} withBorder padding="md" radius="md">
              <Stack gap="sm" h="100%">
                <Group justify="space-between" align="flex-start">
                  <div>
                    <Title order={4}>{recommendation.title}</Title>
                    <Text size="sm" c="dimmed">{recommendation.role}</Text>
                  </div>
                  <Badge color={recommendation.requiresHfToken ? "orange" : "blue"}>
                    {recommendation.requiresHfToken ? "HF access required" : "Recommended"}
                  </Badge>
                </Group>
                <Text size="sm" ff="monospace" style={{ overflowWrap: "anywhere" }}>
                  {recommendation.modelName}
                </Text>
                <Group gap="xs">
                  <Badge variant="light">{recommendation.device}</Badge>
                  <Badge variant="light">{recommendation.precision}</Badge>
                  <Badge variant="light">{recommendation.license}</Badge>
                </Group>
                <Text size="sm" c="dimmed" flex={1}>{recommendation.description}</Text>
                <Button
                  aria-label={`Download ${recommendation.title}`}
                  disabled={disabled}
                  loading={submittingModelName === recommendation.modelName}
                  onClick={() => onDownload(recommendation)}
                >
                  {buttonLabel}
                </Button>
              </Stack>
            </Card>
          );
        })}
      </SimpleGrid>
    </Stack>
  );
}
