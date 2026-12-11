// Copyright (C) 2024 Intel Corporation
// SPDX-License-Identifier: Apache-2.0

import { createAsyncThunk, AsyncThunkPayloadCreator, AsyncThunk } from "@reduxjs/toolkit";

type ThunkAPIConfig = {
  rejectValue: unknown;
};

export const createAsyncThunkWrapper = <Returned, ThunkArg = void>(
  type: string,
  thunk: AsyncThunkPayloadCreator<Returned, ThunkArg, ThunkAPIConfig>,
): AsyncThunk<Returned, ThunkArg, ThunkAPIConfig> => {
  return createAsyncThunk<Returned, ThunkArg, ThunkAPIConfig>(
    type,
    async (arg, thunkAPI) => {
      return Promise.resolve()
        .then(() => thunk(arg, thunkAPI))
        .catch((error: unknown) => thunkAPI.rejectWithValue(error));
    },
  );
};
