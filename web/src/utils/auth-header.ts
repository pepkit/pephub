// The Authorization header for a signed-in user, or no header when signed out.
// PEPhub answers 401 to any token it did not issue, so never send a placeholder.
export const authHeader = (jwt: string | null | undefined): Record<string, string> =>
  jwt ? { Authorization: `Bearer ${jwt}` } : {};
