import { createBrowserRouter } from 'react-router'
import { RequireAuth } from '@/components/app-shell'
import { DataQualityPage } from '@/pages/data-quality'
import { DatasetsPage } from '@/pages/datasets'
import { JobPage } from '@/pages/job'
import { LoginPage } from '@/pages/login'
import { MappingPage } from '@/pages/mapping'
import { NotFound, Placeholder } from '@/pages/placeholder'
import { OverviewPage } from '@/pages/overview'
import { UploadPage } from '@/pages/upload'

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  {
    element: <RequireAuth />,
    children: [
      { index: true, element: <OverviewPage /> },
      { path: 'findings', element: <Placeholder title="Findings" /> },
      { path: 'ask', element: <Placeholder title="Ask" /> },
      { path: 'rules', element: <Placeholder title="Rules" /> },
      { path: 'evaluation', element: <Placeholder title="Evaluation" /> },
      { path: 'datasets', element: <DatasetsPage /> },
      { path: 'datasets/upload', element: <UploadPage /> },
      { path: 'datasets/:id/mapping', element: <MappingPage /> },
      { path: 'datasets/:id/quality', element: <DataQualityPage /> },
      { path: 'jobs/:id', element: <JobPage /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])
