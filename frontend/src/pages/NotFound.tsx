import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { Icon } from '../components/Icons'

export function NotFoundPage() {
  const { user } = useAuth()
  return (
    <div className="notfound-screen">
      <div className="notfound-card">
        <span className="brand-logo large">
          <Icon name="shield" size={30} />
        </span>
        <div className="eyebrow">Error 404</div>
        <h1>That road does not exist</h1>
        <p className="muted">The page you were looking for has moved, been renamed, or never existed.</p>
        <div className="row gap wrap center">
          <Link to={user ? '/' : '/login'} className="btn btn-primary btn-md">
            <Icon name="dashboard" size={16} />
            <span>{user ? 'Back to dashboard' : 'Go to sign in'}</span>
          </Link>
          {user && (
            <Link to="/map" className="btn btn-secondary btn-md">
              <Icon name="map" size={16} />
              <span>Open risk map</span>
            </Link>
          )}
        </div>
      </div>
    </div>
  )
}
