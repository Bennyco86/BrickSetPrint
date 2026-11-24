import { useState, useEffect } from 'react'
import OnboardingWizard from './components/OnboardingWizard'
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import Header from './components/Header'
import ApiErrorProvider from './components/ApiErrorProvider'
import { AuthProvider, useAuth } from './contexts/AuthContext'
import LoginPage from './pages/LoginPage'
import BrowsePage from './pages/BrowsePage'
import WorkflowPage from './pages/WorkflowPage'
import SetDetailPage from './pages/SetDetailPage'
import SettingsPage from './pages/SettingsPage'
import ProjectsPage from './pages/ProjectsPage'
import ProjectDetailPage from './pages/ProjectDetailPage'
import AttributionsPage from './pages/AttributionsPage'
import DocumentationPage from './pages/DocumentationPage'
import { apiFetch } from './api'

function ProtectedRoute({ children }) {
  const { isAuthenticated, isLoading } = useAuth()

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-dk-6">Loading...</div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  return children
}

function OptionalOnboarding({ enabled, onComplete }) {
  const { pathname } = useLocation()
  if (!enabled || ['/', '/workflow', '/login'].includes(pathname)) return null
  return <OnboardingWizard onComplete={onComplete} />
}

function App() {
  const [showOnboarding, setShowOnboarding] = useState(false)
  const [checkingOnboarding, setCheckingOnboarding] = useState(true)

  useEffect(() => {
    checkOnboardingStatus()
  }, [])

  const checkOnboardingStatus = async () => {
    try {
      const r = await apiFetch('/api/settings')
      if (r.ok) {
        const data = await r.json()
        setShowOnboarding(!data.onboarding_wizard_complete)
      }
    } catch (e) {
      console.error('Failed to check onboarding status:', e)
    } finally {
      setCheckingOnboarding(false)
    }
  }

  const handleOnboardingComplete = () => {
    setShowOnboarding(false)
  }

  return (
    <Router>
      <AuthProvider>
        <div className="min-h-screen flex flex-col">
          <Header />
          <main className="mx-auto w-full max-w-6xl flex-1 border-x-4 border-dk-3 bg-dk-1 px-6 py-8 shadow-2xl">
            <ApiErrorProvider>
              <Routes>
                <Route path="/login" element={<LoginPage />} />
                <Route path="/" element={<ProtectedRoute><WorkflowPage /></ProtectedRoute>} />
                <Route path="/workflow" element={<ProtectedRoute><WorkflowPage /></ProtectedRoute>} />
                <Route path="/search" element={<Navigate to="/browse" replace />} />
          <Route path="/browse" element={<ProtectedRoute><BrowsePage /></ProtectedRoute>} />
                <Route path="/set/:setNum" element={<ProtectedRoute><SetDetailPage /></ProtectedRoute>} />
                <Route path="/projects" element={<ProtectedRoute><ProjectsPage /></ProtectedRoute>} />
                <Route path="/projects/:projectId" element={<ProtectedRoute><ProjectDetailPage /></ProtectedRoute>} />
                <Route path="/settings" element={<ProtectedRoute><SettingsPage /></ProtectedRoute>} />
                <Route path="/settings/cache" element={<ProtectedRoute><SettingsPage /></ProtectedRoute>} />
                <Route path="/settings/database" element={<ProtectedRoute><SettingsPage /></ProtectedRoute>} />
                <Route path="/guide" element={<ProtectedRoute><DocumentationPage /></ProtectedRoute>} />
                <Route path="/attributions" element={<ProtectedRoute><AttributionsPage /></ProtectedRoute>} />
              </Routes>
            </ApiErrorProvider>
          </main>
          <footer className="border-t border-dk-3 bg-dk-2 mt-auto py-3 px-4 text-center text-sm text-dk-5">
            <p>
              BrickSetPrint is free, made by <a href="https://aotearoalabs.co.nz" target="_blank" rel="noreferrer" className="font-semibold text-mint underline">Aotearoa Labs</a>.
              {' '}Need help setting up your printer, or parts printed? <a href="https://www.quality3ds.com" target="_blank" rel="noreferrer" className="font-semibold text-mint underline">Quality3Ds</a>.
              {' '}<a href="https://buymeacoffee.com/bennycohen" target="_blank" rel="noreferrer" className="font-semibold text-orange-300 underline">☕ Buy me a coffee</a>
            </p>
            <p className="mt-1 text-xs text-dk-5/70">
              LEGO&reg; is a trademark of the LEGO Group, which does not sponsor, authorise or endorse this project. Built on scubar/brickgen (MIT).
            </p>
          </footer>
          {/* Show onboarding wizard if not completed */}
          <OptionalOnboarding enabled={!checkingOnboarding && showOnboarding} onComplete={handleOnboardingComplete} />
        </div>
      </AuthProvider>
    </Router>
  )
}

export default App
