import { Alert, Spin } from 'antd'
import PageHeader from '../../components/pc/PageHeader'
import { useIsPhone } from '../../components/pc/useIsPhone'
import { useEffect, useState } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import client from '../../api/client'
import { useAppStore } from '../../store'
import type { GoodsProduct, InventoryLocation } from '../../api/goods'
import Receiving from './Receiving'
import Transfers from './Transfers'
import Counts from './Counts'
import './goods.css'

// The pages from before 移货 and the one 盘点 (owner, 2026-11-24 and 2026-12-01). They keep their addresses for the
// records made on them: a receipt, a transfer or a count opens by its number. Nothing in the menus starts a new one
// here: a new count goes to 盘点 Stocktake, and the old 收货 and 调拨 forms say that 移货 took their place.
export default function GoodsPage({ initialTab }: { initialTab: 'receiving' | 'transfers' | 'counts' }) {
  const phone = useIsPhone()
  const [params] = useSearchParams()
  const selectedStore = useAppStore(state => state.selectedStore)
  const [products, setProducts] = useState<GoodsProduct[]>([])
  const [locations, setLocations] = useState<InventoryLocation[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const resumed = params.has('receipt_id') || params.has('transfer_id') || params.has('count_id')
  // 盘点 is one page now: a count with no number is a new count, and that is 盘点 Stocktake.
  const newCount = initialTab === 'counts' && !params.has('count_id')

  useEffect(() => {
    if (newCount) return
    if (!selectedStore || (selectedStore.code === 'ALL' && !resumed)) {
      setLoading(false)
      return
    }
    let current = true
    setProducts([])
    setLocations([])
    setLoading(true)
    setError('')
    Promise.all([
      selectedStore.code === 'ALL' ? Promise.resolve({ data: { items: [] } }) : client.get('/stock', { params: {
        store_code: selectedStore.code, page: 1, page_size: 500,
      } }),
      client.get('/inventory/locations'),
    ]).then(([stockResponse, locationResponse]) => {
      if (!current) return
      setProducts(stockResponse.data.items)
      setLocations(locationResponse.data)
    }).catch(() => {
      if (current) setError('Unable to load goods setup. Check your connection and store access.')
    }).finally(() => {
      if (current) setLoading(false)
    })
    return () => { current = false }
  }, [newCount, resumed, selectedStore])

  if (newCount) {
    const product = params.get('product_id')
    return <Navigate replace to={product && /^\d+$/.test(product) ? `/count?product=${product}` : '/count'} />
  }
  if (!selectedStore || (selectedStore.code === 'ALL' && !resumed)) {
    return <Alert type="info" showIcon message="Select one store before handling goods." />
  }
  if (loading) return <Spin />
  if (error) return <Alert type="error" showIcon message={error} />

  const localLocations = locations.filter(item => item.store_id === selectedStore.id)
  const shown = resumed ? locations : localLocations
  const name = { receiving: ['收货', 'Receiving'], transfers: ['调拨', 'Transfers'], counts: ['盘点记录', 'Count record'] }[initialTab]
  return (
    <div className="pc-goods">
      <PageHeader title={name[0]} sub={phone ? undefined : `${name[1]} · ${selectedStore.name}`}
        back={phone ? (initialTab === 'counts' ? { label: '库存', to: '/stock' } : { label: '移货', to: '/move' }) : undefined} />
      {!resumed && <p className="pc-notice">旧页面：新到货和调拨现在用 <Link to="/move">移货 Move stock</Link>，一步记好。</p>}
      {initialTab === 'receiving' ? <Receiving products={products} locations={shown} storeId={selectedStore.id} />
        : initialTab === 'transfers' ? <Transfers products={products} locations={locations} />
        : <Counts products={products} locations={shown} />}
    </div>
  )
}
