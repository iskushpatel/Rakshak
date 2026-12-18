import { Amplify } from 'aws-amplify'
import { CookieStorage } from 'aws-amplify/utils'
import { cognitoUserPoolsTokenProvider } from 'aws-amplify/auth/cognito'

const userPoolId = import.meta.env.VITE_COGNITO_USER_POOL_ID as string | undefined
const userPoolClientId = import.meta.env.VITE_COGNITO_APP_CLIENT_ID as string | undefined
export const authEnabled = Boolean(userPoolId && userPoolClientId)

if (authEnabled) {
  Amplify.configure({ Auth: { Cognito: { userPoolId: userPoolId!, userPoolClientId: userPoolClientId!, loginWith: { email: true } } } })
  cognitoUserPoolsTokenProvider.setKeyValueStorage(new CookieStorage({
    sameSite: 'lax', secure: typeof window !== 'undefined' && window.location.protocol === 'https:', path: '/', expires: 7,
  }))
}

