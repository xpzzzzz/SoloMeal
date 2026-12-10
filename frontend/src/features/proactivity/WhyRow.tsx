import React from 'react';

export function WhyRow({
  why,
  hint,
  onSuppress,
  disabled,
  basis = '根据当前库存或采购草稿计算',
}: {
  why: string;
  hint: string;
  onSuppress?: () => void;
  disabled: boolean;
  basis?: string;
}) {
  return (
    <details className="proactive-why">
      <summary title={basis}>为什么是现在</summary>
      <p>{why}</p>
      {onSuppress && (
        <button className="text-button" disabled={disabled} onClick={onSuppress}>
          {hint}
        </button>
      )}
    </details>
  );
}
