package com.newpet.inventory;

import static com.newpet.core.Data.map;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import com.newpet.core.Data;
import com.newpet.core.Fault;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import org.junit.jupiter.api.Test;

class SaleInventoryTest {
    private static final Instant END=Instant.parse("2030-06-01T12:00:00.000Z");
    private record Fixture(Data db,SaleInventory inventory,SaleInventory.Locked locked) {}
    private Fixture fixture(Instant expires,int qty,String status) { return fixture(expires,qty,status,true); }
    private Fixture fixture(Instant expires,int qty,String status,boolean enabled) {
        Data db=mock(Data.class);
        when(db.rows(contains("FROM consumption_order_item i"),eq("9"),eq("21"))).thenReturn(List.of(
                map("item","300","sku","17","item_kind","product","requested_quantity",2,"confirmed_quantity",2,
                    "item_original_unit_price",new BigDecimal("1.00"))));
        when(db.rows(contains("FROM inventory_reservation r"),eq("9"),eq("21"))).thenReturn(List.of(
                map("item","300","sku","17","reserved_qty",qty,"reservation_status",status,"expires_at",expires,"version","1")));
        when(db.one(contains("FROM product_sku"),eq("9"),eq("17"))).thenReturn(
                map("sku_id","17","product_enabled",enabled,"on_hand_inventory_qty",5,"reserved_inventory_qty",2,"row_version","1"));
        SaleInventory inventory=new SaleInventory(db,null,null);
        return new Fixture(db,inventory,inventory.lock("9","21"));
    }
    private static void conflict(org.junit.jupiter.api.function.Executable operation) {
        Fault fault=assertThrows(Fault.class,operation);
        assertEquals(409,fault.status);assertEquals("STATE_CONFLICT",fault.code);
    }
    @Test void salesAndExpiryUseComplementarySidesOfExactDatabaseMillisecond() {
        var f=fixture(END,2,"held");
        when(f.db.now()).thenReturn(END.minusMillis(1));
        assertDoesNotThrow(()->f.inventory.requireDue(f.locked,END));
        assertFalse(f.inventory.expiredHeld(f.locked,END));
        for(Instant now:List.of(END,END.plusMillis(1))) {
            when(f.db.now()).thenReturn(now);
            conflict(()->f.inventory.requireDue(f.locked,END));
            conflict(()->f.inventory.sell(f.locked));
            assertTrue(f.inventory.expiredHeld(f.locked,END));
        }
        verify(f.db,never()).write(anyString(),any(Object[].class));
    }
    @Test void unlimitedReservationsCanSettleButNeverExpire() {
        var f=fixture(null,2,"held");
        assertDoesNotThrow(()->f.inventory.requireDue(f.locked,null));
        assertFalse(f.inventory.expiredHeld(f.locked,null));
        verify(f.db,never()).write(anyString(),any(Object[].class));
    }
    @Test void delistedSkuCannotBeWaivedButKeepsItsExistingHoldAndExpiry() {
        var f=fixture(END,2,"held",false);
        when(f.db.now()).thenReturn(END.minusMillis(1));
        assertDoesNotThrow(()->f.inventory.requireDue(f.locked,END));
        Fault fail=assertThrows(Fault.class,()->f.inventory.requireSellable(f.locked));
        assertEquals(422,fail.status);assertEquals("INVENTORY_UNAVAILABLE",fail.code);
        when(f.db.now()).thenReturn(END);
        assertTrue(f.inventory.expiredHeld(f.locked,END));
        verify(f.db,never()).write(anyString(),any(Object[].class));
    }
    @Test void inconsistentQuantityDeadlineOrSoldReservationIsNotPayable() {
        var wrongAmount=fixture(END,1,"held");
        when(wrongAmount.db.now()).thenReturn(END.minusMillis(1));
        conflict(()->wrongAmount.inventory.requireDue(wrongAmount.locked,END));
        var wrongDate=fixture(END,2,"held");
        when(wrongDate.db.now()).thenReturn(END.minusMillis(1));
        conflict(()->wrongDate.inventory.requireDue(wrongDate.locked,END.plusMillis(1)));
        var sold=fixture(END,2,"sold");
        when(sold.db.now()).thenReturn(END.plusMillis(3));
        conflict(()->sold.inventory.expiredHeld(sold.locked,END));
        verify(sold.db,never()).write(anyString(),any(Object[].class));
    }
}
