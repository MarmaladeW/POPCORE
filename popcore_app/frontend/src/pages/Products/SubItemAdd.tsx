import { useState } from 'react'
import { Button, Input, InputNumber } from 'antd'
import useCheckoutMutation from '../Sales/useCheckoutMutation'

const validBoxes = (value?: number | null): value is number => Number.isInteger(value) && value! >= 1 && value! <= 100

// Managers add a product's sub-items: confirmed designs (<SKU>-01, -02…) and its 整端 sealed set
// (<SKU>-SET, 1 set = N boxes). Neither adds stock; counts and receipts do that.
// A box whose 盒/端 is already typed (编辑 Edit) is offered its set with that number, in one tap: the size is
// asked once (owner, 2026-12-02). 改盒数 opens the number first, for a set of another size.
export default function SubItemAdd({ productId, canAddSealedSet, boxesPerSet, onSaved }: {
  productId: number; canAddSealedSet: boolean; boxesPerSet?: number | null; onSaved: () => void
}) {
  const known = canAddSealedSet && validBoxes(boxesPerSet) ? boxesPerSet : null
  const [form, setForm] = useState<'designs' | 'sealed_set'>()
  const [designText, setDesignText] = useState('')
  const [boxes, setBoxes] = useState<number | null>(known)
  const mutation = useCheckoutMutation(() => { setForm(undefined); setDesignText(''); setBoxes(null); onSaved() })
  const locked = mutation.pending || mutation.saving
  const names = designText.split('\n').map(name => name.trim()).filter(Boolean)
  const duplicate = new Set(names.map(name => name.normalize('NFKC').toLocaleLowerCase())).size !== names.length
  const ready = form === 'designs' ? names.length > 0 && names.length <= 100 && !duplicate : validBoxes(boxes)
  const saveSet = (size: number) => void mutation.run(`/products/${productId}/sealed-set`, { boxes_per_set: size })
  function save() {
    if (!ready || locked) return
    if (form === 'designs') void mutation.run(`/products/${productId}/designs`, { design_names: names })
    else saveSet(boxes!)
  }
  const askSize = () => { setBoxes(known); setForm('sealed_set') }

  if (!form) return <>
    <div className="pc-sub-add">
      <Button size="small" disabled={locked} onClick={() => setForm('designs')}>+ 确认款 Add designs</Button>
      {canAddSealedSet && (known
        ? <span className="pc-sub-offer">
            <Button size="small" type="primary" loading={mutation.saving} disabled={locked}
              aria-label={`Add sealed set, ${known} boxes per set`} onClick={() => saveSet(known)}>+ 整端 · 1 端 = {known} 盒</Button>
            <Button size="small" type="text" disabled={locked} aria-label="Change boxes per sealed set" onClick={askSize}>改盒数</Button>
          </span>
        : <Button size="small" disabled={locked} onClick={askSize}>+ 整端 Add sealed set</Button>)}
    </div>
    {(mutation.error || mutation.pending) && <div className="pc-sub-add-form">{mutation.notice}</div>}
  </>
  return <div className="pc-sub-add-form">
    {form === 'designs' ? <label>款式名字，每行一个 · Design names, one per line
      <Input.TextArea aria-label="Design names, one per line" rows={4} value={designText} disabled={locked}
        onChange={event => setDesignText(event.target.value)} /></label>
      : <label>一端几盒 · Boxes per sealed set
        <InputNumber aria-label="Boxes per sealed set" min={1} max={100} precision={0} value={boxes} disabled={locked}
          inputMode="numeric" onChange={value => setBoxes(value)} /></label>}
    {form === 'designs' && duplicate && <p className="pc-sub-error">Each design name must be unique.</p>}
    {mutation.notice}
    <div className="pc-sub-add">
      <Button type="primary" size="small" disabled={!ready || locked} loading={mutation.saving} onClick={save}>
        {form === 'designs' ? `保存 ${names.length || ''} 款 Save` : '保存 Save'}</Button>
      <Button size="small" disabled={locked} onClick={() => setForm(undefined)}>取消 Cancel</Button>
    </div>
  </div>
}
