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
import { RouterProvider, createBrowserRouter, redirect, useRouteError } from 'react-router-dom';
import type { RouteObject } from 'react-router-dom';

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
import { errDetail, initTelltale, report, setRoute } from './telltale';

registerAllModules();
// Before React renders, so an error thrown while mounting is reported too.
initTelltale();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      // retry once, but never after a 429: that only adds to the count
      retry: (failureCount, error) => (error as AxiosError)?.response?.status !== 429 && failureCount < 1,
    },
  },
});

// Shown when a page crashes. The router catches an error a page throws before
// any boundary inside the app can, so it is reported from here.
const RouteError = () => {
  const error = useRouteError();
  React.useEffect(() => {
    report('render_crash', { message: (error as Error)?.message, detail: errDetail(error) });
  }, [error]);
  return (
    <div className="container py-5">
      <h3>Something went wrong</h3>
      <p>Sorry, this page could not be shown. It has been reported. Sign in and use Send feedback to tell us more.</p>
      <a href="/">Back to the home page</a>
    </div>
  );
};

const routes: RouteObject[] = [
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
];

const router = createBrowserRouter(routes.map((route) => ({ ...route, errorElement: <RouteError /> })));

// Which page the user is on, as a route pattern (/:namespace/:project), never
// the real URL: a project's name can be private.
const routePattern = (matches: { route: { path?: string } }[]) =>
  matches.length ? matches[matches.length - 1].route.path || '/' : '/';
setRoute(routePattern(router.state.matches));
router.subscribe((state) => setRoute(routePattern(state.matches)));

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
