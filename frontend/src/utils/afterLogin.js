// Where to go after logging in or signing up: back to the invite link that
// sent the user to log in, or to My Events.
export function afterLoginPath(location) {
  const from = location.state?.from;
  return typeof from === 'string' && from.startsWith('/invite/')
    ? from
    : '/events';
}
