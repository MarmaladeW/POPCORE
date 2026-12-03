import { Button, Drawer, Grid } from 'antd'
import RoleGuard from '../../components/RoleGuard'
import { ProductDetailBody, useProductDetail, type ProductDetailData } from './ProductDetail'
import type { StockFigureValue } from '../../lib/inventoryView'

const { useBreakpoint } = Grid

interface Props {
  productId: number | null
  stockTotal: StockFigureValue
  onClose: () => void
  onEdit: (p: ProductDetailData) => void
  onOpen?: (id: number) => void
  onChanged?: () => void
}

// Phone: the product detail as a full-screen sheet with 编辑 (desktop shows it beside the table).
export default function ProductDetailDrawer({ productId, stockTotal, onClose, onEdit, onOpen, onChanged }: Props) {
  const detail = useProductDetail(productId)
  const product = detail.product
  const screens = useBreakpoint()
  const isMobile = !screens.md
  return (
    <Drawer
      open={!!productId}
      onClose={onClose}
      width={isMobile ? '100%' : 420}
      style={isMobile ? { position: 'fixed', top: 0, bottom: 0 } : undefined}
      title={product ? <span className="pc-prod-name"><strong>{product.jizhanming || product.name_cn_en || '—'}</strong><small>{product.sku}</small></span> : 'Product Detail'}
      styles={{ body: { padding: 0 } }}
      footer={product ? <RoleGuard minRole="manager"><Button type="primary" onClick={() => onEdit(product)}>编辑 Edit</Button></RoleGuard> : null}
    >
      <ProductDetailBody detail={detail} stockTotal={stockTotal} onOpen={onOpen} onChanged={onChanged} />
    </Drawer>
  )
}
