import { useCallback, useEffect, useState } from 'react';
import * as api from './api';

// The project list and current choice, shared by the Knowledge Base and Evaluate pages.
export default function useProjects() {
  const [projects, setProjects] = useState([]);
  const [projectId, setProjectId] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    api
      .listProjects()
      .then((list) => {
        setProjects(list);
        setProjectId((current) => current || list[0]?.id || '');
      })
      .catch((err) => setError(err.message));
  }, []);

  const create = useCallback(async (name) => {
    const project = await api.createProject(name);
    setProjects((list) => [project, ...list]);
    setProjectId(project.id);
    setError('');
  }, []);

  return { projects, projectId, setProjectId, create, error };
}
