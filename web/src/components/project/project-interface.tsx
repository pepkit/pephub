import { useEffect, useRef, useState } from 'react';
import { Fragment } from 'react';
import { Controller, useForm } from 'react-hook-form';
import toast from 'react-hot-toast';
import yaml from 'js-yaml';

import { useProjectPage } from '../../contexts/project-page-context';
import { useSession } from '../../contexts/session-context';
import { useTotalProjectChangeMutation } from '../../hooks/mutations/useTotalProjectChangeMutation';
import { useProjectAnnotation } from '../../hooks/queries/useProjectAnnotation';
import { useProjectConfig } from '../../hooks/queries/useProjectConfig';
import { useProjectHistory } from '../../hooks/queries/useProjectHistory';
import { useSampleTable } from '../../hooks/queries/useSampleTable';
import { useSubsampleTable } from '../../hooks/queries/useSubsampleTable';
import { useView } from '../../hooks/queries/useView';
import { useCurrentHistoryId } from '../../hooks/stores/useCurrentHistoryId';
import { useProjectPageView } from '../../hooks/stores/useProjectPageView';
import { useProjectSelectedView } from '../../hooks/stores/useProjectSelectedViewStore';
import { getOS } from '../../utils/etc';
import { canEdit } from '../../utils/permissions';
import { arraysToSampleList, sampleListToArrays } from '../../utils/sample-table';
import { SampleTable } from '../tables/sample-table';
import { ProjectConfigEditor } from './project-config';
import { ProjectValidationAndEditButtons } from './project-validation-and-edit-buttons';
import { StandardizeMetadataModal } from '../modals/standardize-metadata';
import { useStandardizeModalStore } from '../../hooks/stores/useStandardizeModalStore'
import { useSchemaVersions } from '../../hooks/queries/useSchemaVersions';
import { useSchemaJson } from '../../hooks/queries/useSchemaJson';
import { useClientSidePepValidation } from '../../hooks/useClientSidePepValidation';

type Props = {
  projectConfig: ReturnType<typeof useProjectConfig>['data'];
  projectInfo: ReturnType<typeof useProjectAnnotation>['data'];
  sampleTable: ReturnType<typeof useSampleTable>['data'];
  subSampleTable: ReturnType<typeof useSubsampleTable>['data'];
  sampleTableIndex: string;
};

type ProjectUpdateFields = {
  config: string;
  samples: any[][];
  subsamples: any[][];
};

export const ProjectInterface = (props: Props) => {
  const { projectConfig, sampleTable, subSampleTable, sampleTableIndex } = props;

  const { user } = useSession();
  const projectDataRef = useRef<HTMLDivElement>(null);

  const [filteredSamples, setFilteredSamples] = useState<string[]>([]);

  const { showStandardizeMetadataModal, setShowStandardizeMetadataModal } = useStandardizeModalStore();
  const [resetStandardizedData, setResetStandardizedData] = useState(false);

  // get namespace, name, tag
  const { namespace, projectName, tag } = useProjectPage();
  const { data: projectInfo } = useProjectAnnotation(namespace, projectName, tag);

  // get the value of which history id is being viewed
  const { currentHistoryId } = useCurrentHistoryId();

  const { data: historyData } = useProjectHistory(namespace, projectName, tag, currentHistoryId);

  // fetch the page view (samples, subsamples, config)
  // this is not the DATA view, which is a separate idea
  const { pageView, setPageView } = useProjectPageView();

  // the is the DATA view, i.e. a slice of the sample table
  const { view } = useProjectSelectedView();

  const { data: viewData } = useView({
    namespace,
    project: projectName,
    tag,
    view,
    enabled: !!view,
  });
  const viewSamples = viewData?.samples || [];

  // form to store project updated fields temporarily
  // on the client before submitting to the server
  const projectUpdates = useForm<ProjectUpdateFields>({
    defaultValues: {
      config: projectConfig?.config || '',
      samples: sampleListToArrays(sampleTable?.items || []),
      subsamples: sampleListToArrays(subSampleTable?.items || []),
    },
  });

  const newSamples = projectUpdates.watch('samples');
  const newSubsamples = projectUpdates.watch('subsamples');
  const newConfig = projectUpdates.watch('config');

  // Client-side live validation via peprs WASM.
  const { data: schemaJson } = useSchemaJson(projectInfo?.pep_schema);

  const liveValidationInput = (() => {
    try {
      const samples = arraysToSampleList(newSamples || [], 'Sample') as unknown as Record<string, unknown>[];
      const subsamplesParsed = newSubsamples && newSubsamples.length > 1
        ? [arraysToSampleList(newSubsamples, 'Subsample') as unknown as Record<string, unknown>[]]
        : undefined;
      return { samples, subsamples: subsamplesParsed, parseError: undefined as string | undefined };
    } catch (e) {
      return {
        samples: undefined,
        subsamples: undefined,
        parseError: e instanceof Error ? e.message : String(e),
      };
    }
  })();

  const { isValidating, result: validationResult } = useClientSidePepValidation({
    configYaml: newConfig,
    samples: liveValidationInput.samples,
    subsamples: liveValidationInput.subsamples,
    schema: schemaJson,
    enabled: !!schemaJson && !liveValidationInput.parseError,
  });

  const effectiveValidationResult = liveValidationInput.parseError
    ? { state: 'error' as const, message: liveValidationInput.parseError }
    : validationResult;

  const userCanEdit = projectInfo && canEdit(user, projectInfo);

  const { isPending: isSubmitting, submit } = useTotalProjectChangeMutation(namespace, projectName, tag);

  // The project version this editor was loaded with. It is sent back on save
  // so the server can refuse a save that would undo someone else's newer work.
  // The page remounts this component whenever fresh project data arrives, so
  // this is the version the editor is actually showing.
  const baseVersionRef = useRef<string | undefined>(props.projectInfo?.last_update_date);

  const setNewSamples = (samples: any[][]) => {
    projectUpdates.setValue('samples', samples, { shouldDirty: true });
  }

  const handleSubmit = () => {
    setResetStandardizedData(false);

    const values = projectUpdates.getValues();

    try {
      const samplesParsed = arraysToSampleList(values.samples, 'Sample');
      const subsamplesParsed = arraysToSampleList(values.subsamples, 'Subsample');
      // const configParsed = yaml.load(values.config) as Record<string, unknown>;
      
      // // check if 'name' value exists in config for PEPhub PEP
      // if (!('name' in configParsed) || (('name' in configParsed) && (!configParsed.name))) {
      //   const errorMessage = `PEPs used with PEPhub must have a "name" value specified in the project config.`;
      //   throw new Error(errorMessage);
      // }

      // console.log(samplesParsed)
      // I added a print here to show that right before the sample table gets submitted with any column 
      // reordering you might have done (copy a column to a different index, then delete original column), 
      // the parsed sample table actually has the rearranged columns. Something in the API or database is 
      // probably keeping the original column header order if it detects no changes in the column header 
      // values themselves

      submit(
        {
          config: values.config,
          samples: samplesParsed,
          subsamples: subsamplesParsed,
          baseVersion: baseVersionRef.current,
        },
        {
          onSuccess: (response) => {
            // keep editing from the version we just wrote
            const version = response?.data?.version;
            if (version) {
              baseVersionRef.current = version;
            }
          },
        },
      );
    } catch (e) {
      toast((t) => (
        <div className='my-1'>
          <p><strong>{'The project could not be saved.'}</strong></p>
          {e instanceof Error ?
            <p>{e.message + ''}</p> : <p>An unknown error occurred.</p>
          }
          <button className='btn btn-sm btn-danger float-end mt-3' onClick={() => toast.dismiss(t.id)}>
            Dismiss
          </button>
        </div>
      ), {
        duration: 16000,
        position: 'top-center',
      });
    }
  };

  // keyboard shortcuts
  useEffect(() => {
    // os info
    const os = getOS();

    const handleNavigationKeyDown = (e: KeyboardEvent) => {
      // if we are focused on any of the data elements (sample table, config, etc... dont do anything)
      if (projectDataRef.current?.contains(document.activeElement)) {
        return;
      }
      if (e.key === 'c') {
        setPageView('config');
      }
      if (e.key === 's') {
        setPageView('samples');
      }
      if (e.key === 'u') {
        setPageView('subsamples');
      }
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      let ctrlKey = false;
      switch (os) {
        case 'Mac OS':
          ctrlKey = e.metaKey;
          break;
        default:
          ctrlKey = e.ctrlKey;
          break;
      }
      // SAVE (ctrl + s) — only when the form is actually dirty.
      if (ctrlKey && e.key === 's') {
        if (projectUpdates.formState.isDirty && !isSubmitting) {
          e.preventDefault();
          handleSubmit();
        }
      }

      // DISCARD (ctrl + d)
      if (ctrlKey && e.key === 'd') {
        if (projectUpdates.formState.isDirty && !isSubmitting) {
          e.preventDefault();
          projectUpdates.reset();
        }
      }

      // NAVIGATION ('p' + other keys to go to tabs or open modals)
      if (e.key === 'p') {
        window.addEventListener('keydown', handleNavigationKeyDown);
        setTimeout(() => {
          window.removeEventListener('keydown', handleNavigationKeyDown);
        }, 1000);
      }
    };

    window.addEventListener('keydown', handleKeyDown);

    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, []);

  useEffect(() => {
    if (currentHistoryId !== null) {
      // set global-search-bar z-index to -1
      const globalSearchBar = document.getElementById('global-search-bar');
      if (globalSearchBar) {
        globalSearchBar.style.zIndex = '-1';
      }
    } else {
      // set global-search-bar z-index to 1
      const globalSearchBar = document.getElementById('global-search-bar');
      if (globalSearchBar) {
        globalSearchBar.style.zIndex = '1';
      }
    }
  }, [currentHistoryId]);

  return (
    <Fragment>
        <div className="pt-0 px-2 bg-body-secondary bg-opacity-25" style={{ flex: '0 0 3.5em' }}>
          <ProjectValidationAndEditButtons
            isDirty={projectUpdates.formState.isDirty}
            isUpdatingProject={isSubmitting}
            reset={projectUpdates.reset}
            handleSubmit={handleSubmit}
            filteredSamples={filteredSamples || []}
            validationResult={effectiveValidationResult}
            isValidating={isValidating}
          />
        </div>
        <div ref={projectDataRef} className='d-flex flex-column' style={{flex: 'auto'}}>
          {pageView === 'samples' && (
            <Controller
              control={projectUpdates.control}
              name="samples"
              render={({ field: { onChange } }) => (
                <SampleTable
                  onChange={(samples) => {
                    onChange(samples);
                  }}
                  readOnly={!userCanEdit || view !== undefined}
                  data={
                    view !== undefined
                      ? sampleListToArrays(viewSamples)
                      : currentHistoryId
                      ? sampleListToArrays(historyData?.samples || [])
                      : newSamples
                  }
                  // height={window.innerHeight - 15 - (projectDataRef.current?.offsetTop || 300)}
                  setFilteredSamples={(samples) => setFilteredSamples(samples)}
                  sampleTableIndex={sampleTableIndex}
                  enableSearch
                />
              )}
            />
          )}
          {pageView === 'subsamples' && (
            <Controller
              control={projectUpdates.control}
              name="subsamples"
              render={({ field: { onChange } }) => (
                <SampleTable
                  onChange={(subsamples) => {
                    onChange(subsamples);
                  }}
                  data={currentHistoryId ? sampleListToArrays(historyData?.subsamples?.[0] || []) : newSubsamples}
                  // height={window.innerHeight - 15 - (projectDataRef.current?.offsetTop || 300)}
                  readOnly={!userCanEdit}
                />
              )}
            />
          )}
          {pageView === 'config' && (
            <Controller
              control={projectUpdates.control}
              name="config"
              render={({ field: { onChange } }) => (
                <ProjectConfigEditor
                  value={currentHistoryId ? historyData?.config || '' : newConfig}
                  setValue={(val) => {
                    onChange(val);
                  }}
                  height={window.innerHeight - 15 - (projectDataRef.current?.offsetTop || 300)}
                  readOnly={!userCanEdit}
                />
              )}
            />
          )}
        </div>
        <StandardizeMetadataModal
          show={showStandardizeMetadataModal}
          onHide={() => setShowStandardizeMetadataModal(false)}
          namespace={namespace}
          project={projectName}
          tag={tag}
          sampleTable={sampleTable}
          sampleTableIndex={sampleTableIndex}
          newSamples={newSamples}
          setNewSamples={setNewSamples}
          resetStandardizedData={resetStandardizedData}
          setResetStandardizedData={setResetStandardizedData}
        />
    </Fragment>
  );
};
