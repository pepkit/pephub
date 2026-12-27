import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { toast } from 'react-hot-toast';

import { Sample } from '../../../types';
import { editTotalProject } from '../../api/project';
import { useSession } from '../../contexts/session-context';
import { extractErrorMessage } from '../../utils/etc';

type TotalProjectChangeMutationProps = {
  config?: string;
  samples?: Sample[];
  subsamples?: Sample[];
  baseVersion?: string;
};

export const useTotalProjectChangeMutation = (namespace: string, project: string, tag: string) => {
  const session = useSession();
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: (data: TotalProjectChangeMutationProps) => editTotalProject(namespace, project, tag, session.jwt, data),
    onSuccess: (_data, variables) => {
      // perform an optimistic update -- this prevents a flicker
      queryClient.setQueryData([namespace, project, tag, 'samples'], (oldData: any) => {
        return {
          ...oldData,
          items: variables.samples,
        };
      });

      // perform an optimistic update -- this prevents a flicker
      queryClient.setQueryData([namespace, project, tag, 'subsamples'], (oldData: any) => {
        return {
          ...oldData,
          items: variables.subsamples,
        };
      });

      // perform an optimistic update -- this prevents a flicker
      queryClient.setQueryData([namespace, project, tag, 'config'], (oldData: any) => {
        return {
          ...oldData,
          config: variables.config,
        };
      });

      // invalidate the query to refetch the data
      queryClient.invalidateQueries({
        queryKey: [namespace, project, tag],
      });
      toast.success('Successfully updated the project!');
    },
    onError: (err: AxiosError) => {
      // extract out error message if it exists, else unknown
      const errorMessage = extractErrorMessage(err);
      // A 409 means someone else saved first. It is the one error worth
      // re-reading, and the edits on screen are still unsaved, so give it a
      // longer, dismissible toast instead of one that vanishes in 5 seconds.
      if (err.response?.status === 409) {
        toast(
          (t) => (
            <div className="my-1">
              <p>
                <strong>The project could not be saved.</strong>
              </p>
              <p>{errorMessage}</p>
              <button
                className="btn btn-sm btn-danger float-end mt-3"
                onClick={() => toast.dismiss(t.id)}
              >
                Dismiss
              </button>
            </div>
          ),
          {
            duration: 16000,
            position: 'top-center',
          },
        );
        return;
      }
      toast.error(`${errorMessage}`, {
        duration: 5000,
      });
    },
  });

  return {
    ...mutation,
    submit: mutation.mutate,
  };
};
