// Where to go after logging in or signing up: back to the page that sent the
// user to log in (an invite link, for example), or to My Events.
export function afterLoginPath(location) {
  const from = location.state?.from;
  const isAppPath =
    typeof from === 'string' && from.startsWith('/') && !from.startsWith('//');
  return isAppPath ? from : '/events';
}
