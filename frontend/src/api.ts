import { fetchAuthSession } from 'aws-amplify/auth'

export async function apiFetch(input: RequestInfo | URL, init: RequestInit = {}) {
  const headers = new Headers(init.headers)
  try {
    const token = (await fetchAuthSession()).tokens?.accessToken.toString()
    if (token) headers.set('Authorization', `Bearer ${token}`)
  } catch { /* unauthenticated health and public-share requests remain public */ }
  return fetch(input, { ...init, headers })
}

