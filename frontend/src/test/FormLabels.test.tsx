import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import SearchFilters from '../components/listings/SearchFilters'
import RegisterPage from '../pages/RegisterPage'
import LoginPage from '../pages/LoginPage'

// Screen readers name a field by its label only when the two are associated.
describe('form labels', () => {
  it('names every search filter field', () => {
    render(<SearchFilters onSearch={vi.fn()} />)

    expect(screen.getByLabelText('Neighbourhood').tagName).toBe('SELECT')
    expect(screen.getByLabelText('Min Price').tagName).toBe('INPUT')
    expect(screen.getByLabelText('Max Price').tagName).toBe('INPUT')
    expect(screen.getByLabelText('Min Bedrooms').tagName).toBe('SELECT')
    expect(screen.getByRole('group', { name: 'Type' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'All', pressed: true })).toBeInTheDocument()
  })

  it('names the registration and sign-in fields', () => {
    render(<MemoryRouter><RegisterPage /></MemoryRouter>)
    expect(screen.getByLabelText('Name')).toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveAttribute('type', 'email')
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password')
  })

  it('names the sign-in fields', () => {
    render(<MemoryRouter><LoginPage /></MemoryRouter>)
    expect(screen.getByLabelText('Email')).toBeInTheDocument()
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password')
  })
})
