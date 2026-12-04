// react query stuff
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { ReactQueryDevtools } from '@tanstack/react-query-devtools';
import 'bootstrap-icons/font/bootstrap-icons.css';
// css
import 'bootstrap/dist/css/bootstrap.min.css';
import 'handsontable/dist/handsontable.full.min.css';
import "bootstrap/dist/js/bootstrap.bundle.min.js"
// Language
// handsontable stuff
import { registerAllModules } from 'handsontable/registry';
import React from 'react';
import ReactDOM from 'react-dom/client';
import { HelmetProvider } from 'react-helmet-async';
// notifications
import { Toaster } from 'react-hot-toast';
// routing
import { RouterProvider, createBrowserRouter, redirect } from 'react-router-dom';

import { ApiProvider } from './contexts/api-context';
// custom contexts
import { ProjectPageProvider } from './contexts/project-page-context';
import { SessionProvider } from './contexts/session-context';
import './globals.css';
import { Home } from './pages/Home';
import { LoginSuccessPage } from './pages/LoginSuccess';
import { NamespacePage } from './pages/Namespace';
import { ProjectPage } from './pages/Project';
import { Schema } from './pages/Schema';
import { Browse } from './pages/Browse';
import { SearchPage } from './pages/Search';
import { EidoValidator } from './pages/Validator';

registerAllModules();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      // retry once, but never after a 429: that only adds to the count
      retry: (failureCount, error) => (error as AxiosError)?.response?.status !== 429 && failureCount < 1,
    },
  },
});

const router = createBrowserRouter([
  {
    path: '/',
    element: <Home />,
  },
  {
    path: '/search',
    element: <SearchPage />,
  },
  {
    path: '/validate',
    element: <EidoValidator />,
  },

  {
    path: '/login/success',
    element: <LoginSuccessPage />,
  },
  {
    path: '/:namespace',
    element: <NamespacePage />,
  },
  {
    path: '/:namespace/:project',
    element: (
      <ProjectPageProvider>
        <ProjectPage />
      </ProjectPageProvider>
    ),
  },
  {
    path: '/browse',
    element: <Browse />,
  },
  {
    path: '/schemas',
    loader: async ({ params }) => {
      return redirect(`/browse?view=schemas`);
    },
  },
  {
    path: '/schemas/:namespace',
    loader: async ({ params }) => {
      const { namespace } = params;
      if (namespace === undefined) {
        return redirect('/schemas');
      }
      return redirect(`/${namespace}?view=schemas`);
    },
  },
  {
    path: '/schemas/:namespace/:schema',
    element: <Schema />,
  },
]);

const App: React.FC = () => {
  return (
    <React.StrictMode>
      <HelmetProvider>
        <QueryClientProvider client={queryClient}>
          <SessionProvider>
            <ApiProvider>
              <RouterProvider router={router} />
              <Toaster position="top-right" reverseOrder={false} gutter={8} toastOptions={{ duration: 3000 }} />
              <ReactQueryDevtools initialIsOpen={false} />
            </ApiProvider>
          </SessionProvider>
        </QueryClientProvider>
      </HelmetProvider>
    </React.StrictMode>
  );
};

ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(<App />);
