import { createBrowserRouter } from 'react-router'
import { RequireAuth } from '@/components/app-shell'
import { Loading } from '@/components/states'
import { selectDataset } from '@/lib/dataset'
import { CaseDetailPage } from '@/pages/case-detail'
import { DataQualityPage } from '@/pages/data-quality'
import { DatasetsPage } from '@/pages/datasets'
import { FindingsPage } from '@/pages/findings'
import { JobPage } from '@/pages/job'
import { LoginPage } from '@/pages/login'
import { MappingPage } from '@/pages/mapping'
import { NotFound, RouteError } from '@/pages/placeholder'
import { RulesPage } from '@/pages/rules'
import { AskPage } from '@/pages/ask'
import { UploadPage } from '@/pages/upload'

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage />, errorElement: <RouteError /> },
  {
    element: <RequireAuth />,
    errorElement: <RouteError />,
    hydrateFallbackElement: <Loading />, // while the first page's own code loads
    children: [
      {
        // inside the shell, so the menu survives a broken page
        errorElement: <RouteError />,
        children: [
          // loaded on demand: the chart library is as big as the rest of the app
          { index: true, lazy: async () => ({ Component: (await import('@/pages/overview')).OverviewPage }) },
          {
            path: 'findings',
            element: <FindingsPage />,
            // a shared link names its dataset; pick it before the page reads the selection
            loader: ({ request }) => {
              const dataset = Number(new URL(request.url).searchParams.get('dataset'))
              if (Number.isSafeInteger(dataset) && dataset > 0) selectDataset(dataset)
              return null
            },
          },
          { path: 'cases/:id', element: <CaseDetailPage /> },
          { path: 'ask', element: <AskPage /> },
          { path: 'rules', element: <RulesPage /> },
          // the chart library again: load it on demand
          { path: 'evaluation', lazy: async () => ({ Component: (await import('@/pages/evaluation')).EvaluationPage }) },
          { path: 'datasets', element: <DatasetsPage /> },
          { path: 'datasets/upload', element: <UploadPage /> },
          { path: 'datasets/:id/mapping', element: <MappingPage /> },
          { path: 'datasets/:id/quality', element: <DataQualityPage /> },
          { path: 'jobs/:id', element: <JobPage /> },
          { path: '*', element: <NotFound /> },
        ],
      },
    ],
  },
])
