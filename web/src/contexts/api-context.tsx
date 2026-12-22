import axios, { AxiosError, AxiosInstance } from 'axios';
import React, { createContext, useContext, useEffect, useMemo } from 'react';
import toast from 'react-hot-toast';

import { authHeader } from '../utils/auth-header';
import { useSession } from './session-context';

const VITE_API_HOST = import.meta.env.VITE_API_HOST || '';

type ProviderProps = {
  children: React.ReactNode;
};

const ApiContext = createContext<{
  api: AxiosInstance;
  // @ts-expect-error - its fine to start with undefined
}>(undefined);

export const ApiProvider = ({ children }: ProviderProps) => {
  const { jwt } = useSession();
  const axiosInstance = useMemo(() => axios.create({ baseURL: VITE_API_HOST, headers: authHeader(jwt) }), [jwt]);

  // One handler for every call, on this instance and on the global axios
  // (several files in api/ call the global one).
  useEffect(() => {
    const onError = (error: AxiosError) => {
      const status = error.response?.status;
      if (status === 429) {
        const wait = error.response?.headers['retry-after'];
        const message = jwt
          ? `Slow down, try again in ${wait || 'a few'} seconds.`
          : 'Too many requests. Sign in for higher limits.';
        // one toast, not one per failed call
        toast.error(message, { id: 'rate-limited' });
      }
      return Promise.reject(error);
    };
    const onInstance = axiosInstance.interceptors.response.use(undefined, onError);
    const onGlobal = axios.interceptors.response.use(undefined, onError);
    return () => {
      axiosInstance.interceptors.response.eject(onInstance);
      axios.interceptors.response.eject(onGlobal);
    };
  }, [axiosInstance, jwt]);

  return (
    <ApiContext.Provider
      value={{
        api: axiosInstance,
      }}
    >
      {children}
    </ApiContext.Provider>
  );
};

export const useApi = () => {
  const context = useContext(ApiContext);
  if (context === undefined) {
    throw new Error('useApi must be used within an ApiProvider');
  }
  return context;
};
