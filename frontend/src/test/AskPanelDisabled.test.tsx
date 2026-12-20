import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import axios from 'axios'

vi.mock('axios')

describe('AskPanel without an AI service', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.resetModules()
  })

  it('says so and calls nothing', async () => {
    vi.stubEnv('VITE_ASK_ENABLED', 'false')
    vi.resetModules()
    const { default: AskPanel } = await import('../components/ai/AskPanel')
    render(<AskPanel />)

    expect(screen.getByText(/this free demo does not run/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Ask' })).not.toBeInTheDocument()
    expect(axios.get).not.toHaveBeenCalled()
  })
})
