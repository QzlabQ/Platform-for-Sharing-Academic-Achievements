import { Link, Route, Routes } from 'react-router'
import { ExamplePage } from './ExamplePage'

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<ExamplePage />} />
      <Route
        path="*"
        element={
          <main className="shell py-16">
            <h1 className="text-2xl font-bold">找不到这个页面</h1>
            <Link className="text-primary underline" to="/">
              返回成果检索
            </Link>
          </main>
        }
      />
    </Routes>
  )
}
