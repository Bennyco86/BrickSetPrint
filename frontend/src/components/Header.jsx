import { Link, NavLink, useLocation } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'

function Header() {
  const { isAuthenticated, loginRequired, logout, user } = useAuth()
  const location = useLocation()

  // Don't show header on login page
  if (location.pathname === '/login') {
    return null
  }

  return (
    <header className="bg-dk-2 border-b border-dk-3 shadow-lg">
      <div className="container mx-auto px-4 py-4">
        <div className="flex flex-wrap gap-4 items-center justify-between">
          <Link to="/" className="flex items-center space-x-2 text-dk-5 hover:text-mint transition">
            <h1 className="text-2xl font-bold">BrickSetPrint</h1>
          </Link>
          <nav className="flex flex-wrap items-center gap-2" aria-label="Main navigation">
            {[
              ['/workflow', 'Set to Print'], ['/browse', 'Browse'],
              ['/projects', 'Projects'], ['/guide', 'Guide'],
              ['/settings', 'Settings'], ['/attributions', 'Attributions'],
            ].map(([path, label]) => (
              <NavLink
                key={path}
                to={path === '/workflow' && location.pathname === '/' ? '/' : path}
                aria-current={(path === '/workflow' && location.pathname === '/') ? 'page' : undefined}
                className={({ isActive }) => `px-4 py-2 rounded transition ${
                  isActive || (path === '/workflow' && location.pathname === '/')
                    ? 'bg-mint text-dk-1 hover:opacity-90'
                    : 'bg-dk-3 text-dk-5 hover:bg-mint hover:text-dk-1'
                }`}
              >
                {label}
              </NavLink>
            ))}
            {isAuthenticated && loginRequired && (
              <>
                <span className="px-3 py-2 text-dk-5 text-sm">
                  {user}
                </span>
                <button
                  onClick={logout}
                  className="px-4 py-2 bg-red-600 text-white hover:bg-red-700 rounded transition"
                >
                  Logout
                </button>
              </>
            )}
          </nav>
        </div>
      </div>
    </header>
  )
}

export default Header
