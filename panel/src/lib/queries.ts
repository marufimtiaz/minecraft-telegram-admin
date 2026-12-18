import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, type Backup, type Job, type ServerState, type UpdateCheck, type Worlds } from './api'
import { confirm, notify } from './telegram'

export const useServerState = () =>
  useQuery({ queryKey: ['state'], queryFn: () => api<ServerState>('/api/state'), refetchInterval: 5000 })

export const useBackups = () => useQuery({ queryKey: ['backups'], queryFn: () => api<Backup[]>('/api/backups') })

export const useWorlds = () => useQuery({ queryKey: ['worlds'], queryFn: () => api<Worlds>('/api/worlds') })

export const useLogs = (lines: number, live: boolean) =>
  useQuery({
    queryKey: ['logs', lines],
    queryFn: () => api<{ text: string }>(`/api/logs?n=${lines}`),
    refetchInterval: live ? 5000 : false,
  })

export const useJob = () =>
  useQuery({
    queryKey: ['job'],
    queryFn: () => api<Job | null>('/api/job'),
    refetchInterval: (q) => (q.state.data && !q.state.data.done ? 1000 : false),
  })

export const checkUpdate = () => api<UpdateCheck>('/api/update')

/** Run a server action (after an optional confirmation); progress shows in the job bar. */
export function useAction() {
  const qc = useQueryClient()
  const mutation = useMutation({
    mutationFn: (data: string) => api<Job>('/api/action', { data }),
    onSuccess: (job) => qc.setQueryData(['job'], job),
    onError: (err) => {
      notify('error')
      qc.setQueryData(['job'], {
        id: -1, title: "Couldn't start", done_title: '', data: '', step: null, started: Date.now() / 1000,
        finished: Date.now() / 1000, done: true, ok: false, result: err.message,
      } satisfies Job)
    },
  })
  return {
    run: async (data: string, question?: string) => {
      if (question && !(await confirm(question))) return
      mutation.mutate(data)
    },
    pending: mutation.isPending,
  }
}
