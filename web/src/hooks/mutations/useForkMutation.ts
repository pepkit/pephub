import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { toast } from 'react-hot-toast';
import { useNavigate } from 'react-router-dom';

import { forkProject } from '../../api/project';
import { useSession } from '../../contexts/session-context';
import { extractErrorMessage } from '../../utils/etc';

type NewFork = {
  forkTo: string;
  forkName: string;
  forkTag?: string;
  forkDescription?: string;
  forkIsPrivate?: boolean;
};

export const useForkMutation = (namespace: string, project: string, tag: string) => {
  const navigate = useNavigate();

  const queryClient = useQueryClient();
  const session = useSession();

  const mutation = useMutation({
    mutationFn: (data: NewFork) =>
      forkProject(namespace, project, tag, session.jwt, {
        forkTo: data.forkTo,
        forkName: data.forkName,
        forkTag: data.forkTag,
        forkDescription: data.forkDescription,
        forkIsPrivate: data.forkIsPrivate,
      }),
    onSuccess: (data, variables) => {
      // The server reports the privacy the fork actually got. A fork of a
      // private project stays private, so say so rather than leaving the
      // person thinking they made a public copy.
      toast.success(data?.forced_private ? data.message : 'Project successully forked!', {
        duration: data?.forced_private ? 6000 : undefined,
      });
      queryClient.invalidateQueries({
        queryKey: [variables.forkTo],
      });
      navigate(
        `/${variables.forkTo}/${variables.forkName.toLowerCase()}?tag=${(variables.forkTag || 'default').toLowerCase()}`,
      );
    },
    onError: (err: AxiosError) => {
      // extract out error message if it exists, else unknown
      const errorMessage = extractErrorMessage(err);
      toast.error(`${errorMessage}`, {
        duration: 5000,
      });
    },
  });

  return {
    ...mutation,
    fork: mutation.mutate,
  };
};
