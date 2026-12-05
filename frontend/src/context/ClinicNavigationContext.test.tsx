import test from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { ClinicNavigationProvider, useClinicNavigation } from './ClinicNavigationContext';

const NavigationProbe: React.FC = () => {
  const { activeModule, setActiveModule } = useClinicNavigation();
  return (
    <>
      <output data-testid="active-module">{activeModule}</output>
      <button type="button" onClick={() => setActiveModule('patients')}>Open patients</button>
    </>
  );
};

test('clinic navigation starts on dashboard and updates independently', () => {
  render(
    <ClinicNavigationProvider>
      <NavigationProbe />
    </ClinicNavigationProvider>,
  );

  assert.equal(screen.getByTestId('active-module').textContent, 'dashboard');
  fireEvent.click(screen.getByRole('button', { name: 'Open patients' }));
  assert.equal(screen.getByTestId('active-module').textContent, 'patients');
});
