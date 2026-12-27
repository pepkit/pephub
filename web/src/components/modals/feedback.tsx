// The "Send feedback" dialog. Built from telltale's examples/web-react/
// FeedbackDialog with PEPhub's own modal and fields.
//
// PEPhub asks for no contact: only a signed-in user may send a note, and the
// server stores who they are from their sign-in (sender_hook in
// pephub/telltale_app.py). The server drops a contact typed by anyone else
// (TELLTALE_ANON_CONTACT=false), so showContact stays false here.
import { FC, FormEvent, useState } from 'react';
import { Modal } from 'react-bootstrap';
import toast from 'react-hot-toast';

import { sendFeedback } from '../../telltale';

const CATEGORIES = [
  ['bug', 'Something is broken'],
  ['idea', 'Idea'],
  ['question', 'Question'],
  ['other', 'Other'],
] as const;

type Category = (typeof CATEGORIES)[number][0] | '';

// Telltale leaves the wording to the app: it rejects with the HTTP status.
const whyNotSent = (err: unknown): string => {
  const status = (err as { status?: number } | null)?.status;
  // A caller the server does not take notes from gets what it answers for a
  // path it does not have.
  if (status === 404 || status === 405) {
    return 'Sign in to PEPhub to send feedback.';
  }
  if (status === 429) {
    return 'Too many notes for now. Please try again later.';
  }
  return 'That did not send. Please try again.';
};

interface Props {
  show: boolean;
  onHide: () => void;
  /** Ask for a way to reach the sender. False on PEPhub: see the note above. */
  showContact?: boolean;
}

export const FeedbackModal: FC<Props> = ({ show, onHide, showContact = true }) => {
  const [text, setText] = useState('');
  const [category, setCategory] = useState<Category>('');
  const [contact, setContact] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const close = () => {
    setError(null);
    onHide();
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (sending || !text.trim()) {
      return;
    }
    setSending(true);
    setError(null);
    try {
      await sendFeedback({
        text: text.trim(),
        category: category || undefined,
        contact: showContact ? contact.trim() || undefined : undefined,
      });
      setText('');
      setCategory('');
      setContact('');
      close();
      toast.success('Thanks, your note was sent.');
    } catch (err) {
      setError(whyNotSent(err));
    } finally {
      setSending(false);
    }
  };

  return (
    <Modal centered animation={false} show={show} onHide={close}>
      <form onSubmit={submit}>
        <Modal.Header closeButton>
          <h1 className="modal-title fs-5">Send feedback</h1>
        </Modal.Header>
        <Modal.Body>
          <p className="text-sm">
            This goes to the people who build PEPhub. It records the page you are on, not what is on it.
          </p>
          <label className="form-label" htmlFor="feedback-text">
            What went wrong, or what would help?
          </label>
          <textarea
            id="feedback-text"
            className="form-control mb-3"
            rows={6}
            maxLength={4000}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <label className="form-label" htmlFor="feedback-category">
            Type
          </label>
          <select
            id="feedback-category"
            className="form-select"
            value={category}
            onChange={(e) => setCategory(e.target.value as Category)}
          >
            <option value="">Choose one</option>
            {CATEGORIES.map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
          {showContact && (
            <>
              <label className="form-label mt-3" htmlFor="feedback-contact">
                How can we reach you?
              </label>
              <input
                id="feedback-contact"
                className="form-control"
                type="text"
                maxLength={200}
                value={contact}
                onChange={(e) => setContact(e.target.value)}
              />
            </>
          )}
          {error && (
            <p className="text-danger mt-3 mb-0" role="alert">
              {error}
            </p>
          )}
        </Modal.Body>
        <Modal.Footer>
          <button type="button" className="btn btn-outline-dark" onClick={close}>
            Cancel
          </button>
          <button type="submit" className="btn btn-success" disabled={sending || !text.trim()}>
            {sending ? 'Sending...' : 'Send'}
          </button>
        </Modal.Footer>
      </form>
    </Modal>
  );
};
