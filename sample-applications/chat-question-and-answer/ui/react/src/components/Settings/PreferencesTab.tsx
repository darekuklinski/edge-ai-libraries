// Copyright (C) 2025 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { FormEvent, useCallback, useEffect, useState } from "react"
import { Alert, Button, Checkbox, Group, Stack, Text } from "@mantine/core"
import { AUTH_URL } from "../../config"
import client from "../../utils/client"

type Preferences = {
  show_thinking_process: boolean
}

export function PreferencesTab() {
  const [showThinking, setShowThinking] = useState(false)
  const [loading, setLoading] = useState(true)
  const [loaded, setLoaded] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const [success, setSuccess] = useState("")

  const applyPreferences = (prefs: Preferences) => {
    setShowThinking(prefs.show_thinking_process)
  }

  const load = useCallback(async () => {
    setLoading(true)
    setError("")
    try {
      const response = await client.get<Preferences>(`${AUTH_URL}/preferences`)
      applyPreferences(response.data)
      setLoaded(true)
    } catch {
      setLoaded(false)
      setError("Could not load your preferences. Please retry.")
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError("")
    setSuccess("")
    setSaving(true)
    try {
      const response = await client.put<Preferences>(`${AUTH_URL}/preferences`, {
        show_thinking_process: showThinking,
      })
      applyPreferences(response.data)
      setSuccess("Your preferences have been saved.")
    } catch {
      setError("Could not save your preferences. Please try again.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <Stack maw={480} gap="md">
      {error && (
        <Alert color="red">
          {error}
          {!loaded && !loading && (
            <Button size="xs" variant="subtle" onClick={() => void load()}>
              Retry
            </Button>
          )}
        </Alert>
      )}
      {success && <Alert color="green">{success}</Alert>}
      {loading ? (
        <Text size="sm">Loading preferences…</Text>
      ) : (
        loaded && (
          <form onSubmit={save}>
            <Stack gap="md">
              <div>
                <Checkbox
                  label="Show AI thinking process"
                  description="Display the reasoning steps and information retrieval process when available"
                  checked={showThinking}
                  onChange={(event) => setShowThinking(event.currentTarget.checked)}
                  disabled={saving}
                />
              </div>
              <Group>
                <Button type="submit" loading={saving}>
                  Save preferences
                </Button>
              </Group>
            </Stack>
          </form>
        )
      )}
    </Stack>
  )
}
