import { useState, type FormEvent } from 'react'
import { createComment } from '../../api/comments'
import { toApiError } from '../../api/client'
import type { Comment } from '../../api/types'
import { formatDateTime } from '../../lib/format'
import { Button } from '../ui/Button'
import { TextAreaField } from '../ui/Field'

export interface CommentThreadProps {
  taskId: string
  comments: Comment[]
  onCreated: (comment: Comment) => void
}

export function CommentThread({ taskId, comments, onCreated }: CommentThreadProps) {
  const [body, setBody] = useState('')
  const [isBlocker, setIsBlocker] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const trimmed = body.trim()
    if (!trimmed) {
      setError('Write something before posting.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const created = await createComment(taskId, { body: trimmed, is_blocker: isBlocker })
      onCreated(created)
      setBody('')
      setIsBlocker(false)
    } catch (cause) {
      setError(toApiError(cause).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stack stack--tight">
      {comments.length === 0 ? (
        <p className="card__meta">No comments yet.</p>
      ) : (
        <ul className="list-plain">
          {comments.map((comment) => (
            <li key={comment.id} className={`comment${comment.is_blocker ? ' comment--blocker' : ''}`}>
              <div className="comment__meta">
                <strong>{comment.author.display_name}</strong>
                <span>{formatDateTime(comment.created_at)}</span>
                {comment.is_blocker ? <span className="badge badge--blocker">Blocker</span> : null}
              </div>
              {/* Rendered as a text node: comment bodies are never interpreted as HTML. */}
              <p className="comment__body">{comment.body}</p>
              {comment.mentions.length > 0 ? (
                <p className="card__meta">
                  {`Mentioned: ${comment.mentions.map((mention) => mention.display_name).join(', ')}`}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      )}

      <form onSubmit={submit}>
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : null}
        <TextAreaField
          label="Add a comment"
          name="comment"
          value={body}
          onChange={(event) => setBody(event.target.value)}
          placeholder="Use @name to mention a teammate"
        />
        <label className="row" htmlFor="comment-is-blocker">
          <input
            id="comment-is-blocker"
            type="checkbox"
            checked={isBlocker}
            onChange={(event) => setIsBlocker(event.target.checked)}
          />
          <span>Flag this comment as a blocker</span>
        </label>
        <div className="row" style={{ marginTop: 8 }}>
          <Button type="submit" busy={busy}>
            Post comment
          </Button>
        </div>
      </form>
    </div>
  )
}
