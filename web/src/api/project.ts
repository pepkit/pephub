import axios from 'axios';

import {
  Project,
  ProjectAllHistory,
  ProjectAnnotation,
  ProjectConfigResponse,
  ProjectHistory,
  ProjectViewAnnotation,
  Sample,
} from '../../types';
import { authHeader } from '../utils/auth-header';

const API_HOST = import.meta.env.VITE_API_HOST || '';
const API_BASE = `${API_HOST}/api/v1`;

type ProjectUpdateItems = {
  project_value?: Project | null;
  tag?: string | null;
  is_private?: boolean | null;
  name?: string | null;
  pep_schema?: string | null;
};

type ProjectUpdateMetadata = ProjectUpdateItems & {
  sample_table?: Sample[] | null;
  project_config_yaml?: string | null;
  description?: string | null;
  subsample_tables?: any[][] | null;
};
export type SampleTableResponse = {
  count: number;
  items: Sample[];
};

export type DeleteProjectResponse = {
  message: string;
  registry: string;
};

export type MultiProjectResponse = {
  count: number;
  results: ProjectAnnotation[];
  offset: number;
  limit: number;
};

export type ProjectViewsResponse = {
  namespace: string;
  project: string;
  tag: string;
  views: ProjectViewAnnotation[];
};

export type CreateProjectViewRequest = {
  description?: string;
  viewName: string;
  sampleNames: string[];
  noFail?: boolean;
};

export type CreateProjectViewResponse = {
  message: string;
  registry: string;
};

export type DeleteProjectViewResponse = {
  message: string;
  registry: string;
};

export type ProjectAllHistoryResponse = {
  namespace: string;
  name: string;
  tag: string;
  history: ProjectAllHistory[];
};

export type DeleteProjectHistoryResponse = {
  message: string;
  registry: string;
};

export type RestoreProjectFromHistoryResponse = {
  message: string;
  registry: string;
};

export type StandardizeColsResponse = {
  results: {
    [key: string]: {
      [key: string]: number;
    };
  };
};

export const getProject = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null = null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}?tag=${tag}`;
  if (!token) {
    return axios.get<Project>(url).then((res) => res.data);
  } else {
    return axios.get<Project>(url, { headers: authHeader(token) }).then((res) => res.data);
  }
};

export const getProjectAnnotation = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null = null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/annotation?tag=${tag}`;
  if (!token) {
    return axios.get<ProjectAnnotation>(url).then((res) => res.data);
  } else {
    return axios.get<ProjectAnnotation>(url, { headers: authHeader(token) }).then((res) => res.data);
  }
};

export const getMultiProjectAnnotation = (registry_paths: string[], token: string | null = null) => {
  const param = registry_paths.join(',');
  const url = `${API_BASE}/projects?registry_paths=${param}`;
  if (!token) {
    return axios.get<MultiProjectResponse>(url).then((res) => res.data);
  } else {
    return axios
      .get<MultiProjectResponse>(url, { headers: authHeader(token) })
      .then((res) => res.data);
  }
};

export const getSampleTable = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null = null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/samples?tag=${tag}&raw=true&with_id=true`;
  if (!token) {
    return axios.get<SampleTableResponse>(url).then((res) => res.data);
  } else {
    return axios
      .get<SampleTableResponse>(url, { headers: authHeader(token) })
      .then((res) => res.data);
  }
};

export const getSubsampleTable = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null = null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/subsamples?tag=${tag}&raw=true`;
  if (!token) {
    return axios.get<SampleTableResponse>(url).then((res) => res.data);
  } else {
    return axios
      .get<SampleTableResponse>(url, { headers: authHeader(token) })
      .then((res) => res.data);
  }
};

export const getProjectConfig = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null = null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/config?tag=${tag}&raw=true&format=String`;
  if (!token) {
    return axios.get<ProjectConfigResponse>(url).then((res) => res.data);
  } else {
    return axios
      .get<ProjectConfigResponse>(url, { headers: authHeader(token) })
      .then((res) => res.data);
  }
};

export type ForkResponse = {
  namespace: string;
  project_name: string;
  tag: string;
  registry_path: string;
  is_private: boolean;
  // True when the fork was kept private because the project it came from is
  // private, even though public was asked for.
  forced_private: boolean;
  message: string;
};

export const forkProject = (
  namespace: string | undefined,
  projectName: string | undefined,
  tag: string | undefined = 'default',
  token: string | null = null,
  {
    forkTo,
    forkName,
    forkTag,
    forkDescription,
    forkIsPrivate,
  }: {
    forkTo: string;
    forkName: string;
    forkTag: string | undefined;
    forkDescription: string | undefined;
    forkIsPrivate?: boolean;
  },
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/forks?tag=${tag}`;
  if (!token) {
    return axios
      .post<ForkResponse>(url, {
        fork_to: forkTo,
        fork_name: forkName,
        fork_tag: forkTag || 'default',
        fork_description: forkDescription ?? '',
        is_private: forkIsPrivate ?? false,
      })
      .then((res) => res.data);
  } else {
    return axios
      .post<ForkResponse>(
        url,
        {
          fork_to: forkTo || namespace,
          fork_name: forkName || projectName,
          fork_tag: forkTag || 'default',
          fork_description: forkDescription ?? '',
          is_private: forkIsPrivate ?? false,
        },
        { headers: authHeader(token) },
      )
      .then((res) => res.data);
  }
};

export const deleteProject = (namespace: string, projectName: string, tag: string = 'default', token: string) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}?tag=${tag}`;
  return axios.delete<DeleteProjectResponse>(url, { headers: authHeader(token) });
};

export const editProjectMetadata = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null,
  metadata: ProjectUpdateMetadata,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}?tag=${tag}`;
  return axios.patch(url, metadata, { headers: authHeader(token) });
};

export const editProjectConfig = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null,
  config: string,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}?tag=${tag}`;
  return axios.patch(url, { project_config_yaml: config }, { headers: authHeader(token) });
};

export const editProjectSampleTable = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null,
  sampleTable: Sample[],
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}?tag=${tag}`;
  return axios.patch(
    url,
    {
      sample_table: sampleTable,
    },
    { headers: authHeader(token) },
  );
};

export const editProjectSubsampleTable = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null,
  subsampleTable: Sample[],
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}?tag=${tag}`;
  return axios.patch(
    url,
    {
      subsample_table: subsampleTable,
    },
    { headers: authHeader(token) },
  );
};

export const editTotalProject = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null,
  data: {
    config?: string;
    samples?: Sample[];
    subsamples?: Sample[];
    // the project version this edit started from; the server refuses the save
    // if the project has changed since
    baseVersion?: string;
  },
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}?tag=${tag}`;
  let requestBody = {};
  if (data.baseVersion) {
    requestBody = { ...requestBody, base_version: data.baseVersion };
  }
  if (data.config) {
    requestBody = { ...requestBody, project_config_yaml: data.config };
  }
  if (data.samples) {
    requestBody = { ...requestBody, sample_table: data.samples };
  }
  if (data.subsamples && data.subsamples.length > 0) {
    requestBody = { ...requestBody, subsample_tables: [data.subsamples] };
  }

  return axios.patch(url, requestBody, { headers: authHeader(token) });
};

export const getProjectViews = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null = null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/views?tag=${tag}`;
  if (!token) {
    return axios.get<ProjectViewsResponse>(url).then((res) => res.data);
  } else {
    return axios
      .get<ProjectViewsResponse>(url, { headers: authHeader(token) })
      .then((res) => res.data);
  }
};

export const getView = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  viewName: string,
  token: string | null = null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/views/${viewName}?tag=${tag}&raw=false`;
  if (!token) {
    return axios.get<ProjectViewAnnotation>(url).then((res) => res.data);
  } else {
    return axios
      .get<ProjectViewAnnotation>(url, { headers: authHeader(token) })
      .then((res) => res.data);
  }
};

export const addProjectView = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  token: string | null,
  params: CreateProjectViewRequest,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/views/${params.viewName}?description=${params.description}&tag=${tag}`;
  return axios.post<CreateProjectViewResponse>(
    url,
    params.sampleNames,
    { headers: authHeader(token) }
  );
};

export const deleteProjectView = (
  namespace: string,
  projectName: string,
  tag: string = 'default',
  viewName: string,
  token: string | null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${projectName}/views/${viewName}?tag=${tag}`;
  return axios.delete<DeleteProjectViewResponse>(
    url, 
    { headers: authHeader(token) }
  );
}; 

export const getProjectAllHistory = (namespace: string, name: string, tag: string, jwt: string | null) => {
  const url = `${API_BASE}/projects/${namespace}/${name}/history?tag=${tag}`;
  return axios
    .get<ProjectAllHistoryResponse>(url, { headers: authHeader(jwt) })
    .then((res) => res.data);
};

export const getProjectHistory = (
  namespace: string,
  name: string,
  tag: string,
  jwt: string | null,
  historyId: number | null,
) => {
  const url = `${API_BASE}/projects/${namespace}/${name}/history/${historyId}?tag=${tag}`;
  return axios.get<ProjectHistory>(url, { headers: authHeader(jwt) }).then((res) => res.data);
};

export const deleteProjectHistory = (
  namespace: string,
  name: string,
  tag: string,
  jwt: string | null,
  historyId: number,
) => {
  const url = `${API_BASE}/projects/${namespace}/${name}/history/${historyId}?tag=${tag}`;
  return axios.delete<DeleteProjectResponse>(url, { headers: authHeader(jwt) });
};

export const restoreProjectFromHistory = (
  namespace: string,
  name: string,
  tag: string,
  jwt: string | null,
  historyId: number,
) => {
  const url = `${API_BASE}/projects/${namespace}/${name}/history/${historyId}/restore?tag=${tag}`;
  return axios.post<RestoreProjectFromHistoryResponse>(url, {}, { headers: authHeader(jwt) });
};

export const getStandardizedCols = (
  namespace: string,
  name: string,
  tag: string,
  jwt: string | null,
  schema: string,
) => {
  const url = `${API_BASE}/projects/${namespace}/${name}/standardize?schema=${schema}&tag=${tag}`;
  return axios
    .post<StandardizeColsResponse>(url, { headers: authHeader(jwt) })
    .then((res) => res.data);
};
