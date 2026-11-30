import { useEffect, useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Button, Dialog, DialogActions, DialogContent, DialogTitle } from '@mui/material'
import { FileVideo2, Upload, X } from 'lucide-react'
import { apiClient } from '../../api/client'
import { API_ROUTES, UPLOAD_LIMITS, USER_FACING_ERRORS } from '../../constants/app'
import './UploadDialog.css'

type Props = { open: boolean; onClose: () => void }
type UploadFields = { file: File; title: string; description: string }

async function uploadVideo({ file, title, description }: UploadFields) {
  const form = new FormData()
  form.append('file', file)
  form.append('title', title.trim())
  form.append('description', description.trim())
  const response = await apiClient.post(API_ROUTES.videos, form)
  return response.data
}

export default function UploadDialog({ open, onClose }: Props) {
  const queryClient = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [fileError, setFileError] = useState('')
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const mutation = useMutation({
    mutationFn: uploadVideo,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['videos'] })
      onClose()
    },
  })

  useEffect(() => {
    if (!open) {
      setFile(null)
      setFileError('')
      setTitle('')
      setDescription('')
      mutation.reset()
    }
  }, [open])

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file) return
    if (file.size > UPLOAD_LIMITS.videoFileBytes) {
      setFileError(`Choose a video smaller than ${UPLOAD_LIMITS.videoFileMegabytes} MB.`)
      setFile(null)
      return
    }
    setFileError('')
    mutation.mutate({ file, title, description })
  }

  function selectFile(selectedFile?: File) {
    setFileError('')
    if (selectedFile && selectedFile.size > UPLOAD_LIMITS.videoFileBytes) {
      setFile(null)
      setFileError(`This video is larger than the ${UPLOAD_LIMITS.videoFileMegabytes} MB upload limit.`)
      return
    }
    setFile(selectedFile ?? null)
  }

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="upload-title" PaperProps={{ className: 'upload-dialog-paper' }}>
      <form onSubmit={submit}>
        <DialogTitle className="upload-dialog-title" id="upload-title">
          <span><span className="eyebrow">YOUR STUDIO</span><strong>Upload a video</strong></span>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close upload dialog"><X size={19} /></button>
        </DialogTitle>
        <DialogContent className="upload-dialog-content">
          <label className={`file-picker${file ? ' has-file' : ''}`} htmlFor="video-file">
            <input id="video-file" type="file" accept="video/*" required onChange={(event) => {
              const selectedFile = event.target.files?.[0]
              selectFile(selectedFile)
              if (selectedFile && selectedFile.size > UPLOAD_LIMITS.videoFileBytes) event.target.value = ''
            }} />
            <span className="file-picker-icon"><FileVideo2 size={21} /></span>
            <strong>{file ? file.name : 'Choose a video to upload'}</strong>
            <small>{file ? `${(file.size / (1024 * 1024)).toFixed(1)} MB` : `MP4, MOV, or WebM · up to ${UPLOAD_LIMITS.videoFileMegabytes} MB`}</small>
            <span className="file-picker-button"><Upload size={15} /> Browse files</span>
          </label>

          <label className="form-field">
            <span>Video title <i>*</i></span>
            <input value={title} onChange={(event) => setTitle(event.target.value)} required maxLength={UPLOAD_LIMITS.title} placeholder="Give your video a clear title" />
            <small>{title.length}/{UPLOAD_LIMITS.title}</small>
          </label>

          <label className="form-field">
            <span>Description <i>*</i></span>
            <textarea value={description} onChange={(event) => setDescription(event.target.value)} required maxLength={UPLOAD_LIMITS.description} rows={4} placeholder="What should viewers know about this video?" />
            <small>{description.length}/{UPLOAD_LIMITS.description}</small>
          </label>

          {fileError && <p className="upload-error" role="alert">{fileError}</p>}
          <p className="upload-metadata-note">Maximum video size: {UPLOAD_LIMITS.videoFileMegabytes} MB. Upload date and video duration are recorded by the platform when the video is processed.</p>
          {mutation.isError && <p className="upload-error" role="alert">{USER_FACING_ERRORS.upload}</p>}
        </DialogContent>
        <DialogActions className="upload-dialog-actions">
          <Button onClick={onClose} color="inherit">Cancel</Button>
          <Button type="submit" variant="contained" startIcon={<Upload size={16} />} disabled={!file || Boolean(fileError) || !title.trim() || !description.trim() || mutation.isPending}>
            {mutation.isPending ? 'Uploading…' : 'Upload video'}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  )
}
