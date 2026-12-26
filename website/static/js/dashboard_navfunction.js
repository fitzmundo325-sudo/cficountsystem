/*
═══════════════════════════════════════

██╗   ██╗  ██████╗                 
██║   ██║       ╚██╗   	  ██████╗  
██║   ██║   █████╔╝    	 ██╔═══██╗ 
╚██╗ ██╔╝  ██╔═══╝     	 ██║   ██║ 
 ╚████╔╝   ███████╗  ██  ╚██████╔╝ 
  ╚═══╝    ╚══════╝       ╚═════╝    
 
═══════════════════════════════════════

*/

// --------------------------------------------------
function activate(elm){
	let parent_elm = elm.parentNode.parentNode;
	let all_active = parent_elm.getElementsByClassName("active_nav");

	
	if(all_active.length <= 0){
		all_active = parent_elm.parentNode.getElementsByClassName("active_nav");
	}
	
	
	for(each of all_active){
		each.classList.remove("active_nav");
	}
	
	
	elm.classList.add("active_nav");
	
	let clickable_id = elm.getAttribute("id");
		
		if(!clickable_id){
			clickable_id = elm.getAttribute("clickable");
		}
		
		if(clickable_id){
			clickable_id = clickable_id.replace(/^_/, '');
		}
		
	let url = new URL(window.location.href);
    url.searchParams.set('m', clickable_id);
    
	
	if(getparam("q")){
		localStorage.setItem("search_term",getparam("q"));
	}else{
		localStorage.removeItem("search_term");
	}
	
	
    history.pushState(null, '', url);
	
	
};

function clickOnDashBoard(elm){
	activate(elm);

	closeAllPages();
	hideDashboardContents(false);
	
}


// ====================================
// Administration Section


function showUsersAdminView(elm){
	activate(elm);

	let page = open_modal("users_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
}


function showProductMasterList(elm){
	activate(elm);

	let page = open_modal("product_masterlist", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,true);
	hideDashboardContents(true);
	

	
}



function showClusterPageAdmin(elm){
	activate(elm);

	let page = open_modal("clusters_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	

	
}


function showStoresPageAdmin(elm){
	activate(elm);

	let page = open_modal("stores_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showStoresTargetPageAdmin(elm){
	activate(elm);

	let page = open_modal("targets_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showSupplyMangPageAdmin(elm){
	activate(elm);

	let page = open_modal("supply_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showSysAlayzerPageAdmin(elm){
	activate(elm);

	let page = open_modal("system_analyzer", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showAuditLogPageAdmin(elm){
	activate(elm);

	let page = open_modal("audit_logs_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showInvSyncPageAdmin(elm){
	activate(elm);

	let page = open_modal("/admin/invensync_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


function showWowPageAdmin(elm){
	activate(elm);

	let page = open_modal("/admin/wow_v2?embedded=1", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
}



function showPosSoldPageAdmin(elm){
	activate(elm);

	let page = open_modal("/admin/pos_sold_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showDeliveryPageAdmin(elm){
	activate(elm);

	let page = open_modal("/admin/delivery_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


function showChargeSlipPageAdmin(elm){
	activate(elm);

	let page = open_modal("/admin/charge_slips_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


function showTransactPageAdmin(elm){
	activate(elm);

	let page = open_modal("transact_form_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


// Administration Section END
// ====================================


function removeRetiredBakeryPet(){
	const retiredPet = document.getElementById('system-bakery-pet');
	if (retiredPet) retiredPet.remove();
}

removeRetiredBakeryPet();
document.addEventListener('DOMContentLoaded', removeRetiredBakeryPet, { once: true });

//Store Manager ===============

function showInvSyncStoreUser(elm){
	activate(elm);
	removeRetiredBakeryPet();
	try {
		localStorage.setItem('adminTheme', 'light');
		localStorage.setItem('theme_mode', 'normal');
		if (typeof setAdminTheme === 'function') setAdminTheme(false);
		const themeStylesheet = document.getElementById('theme');
		if (themeStylesheet) themeStylesheet.href = '/static/css/coloring.css';
		const themeForm = new FormData();
		themeForm.append('theme', 'normal');
		fetch('/set_theme', { method: 'POST', body: themeForm, credentials: 'same-origin' }).catch(() => {});
	} catch (error) {}
	const themeToggle = document.getElementById('admin-theme-toggle');
	if (themeToggle) themeToggle.remove();

	let page = open_modal("/store-manager/invensync_details_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}




function showOracleStoreUser(elm){
	activate(elm);

	let page = open_modal("/store-manager/oracle_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'));
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showDailyReportStoreUser(elm){
	activate(elm);

	let page = open_modal("/store-manager/daily_report_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'));
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showDeliveryStoreUser(elm){
	activate(elm);

	let page = open_modal("/store-manager/delivery_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'));
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


function showPOSSoldStoreUser(elm){
	activate(elm);

	let page = open_modal("/store-manager/pos_sold_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'));
	closeAllPages(page,false);
	hideDashboardContents(true);
	
}


function showStoreDataStoreUser(elm){
	activate(elm);

	let page = open_modal("/store-manager/store_data_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'));
	closeAllPages(page,false);
	hideDashboardContents(true);
	
}



function showTAF_CSStoreUser(elm){
	activate(elm);

	let page = open_modal("/store-manager/transaction_activity_form_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'));
	closeAllPages(page,false);
	hideDashboardContents(true);
	
}




function showCSIStoreUser(elm){
	activate(elm);

	let page = open_modal("/store-manager/charge_slip_history_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'));
	closeAllPages(page,false);
	hideDashboardContents(true);
	
}




function showHelpPage(elm){
	activate(elm);

	let page = open_modal("/store-manager/help_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


// =-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=
// Cluster Manager Section Start =====================
// =-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=




function showInvSyncClusterUser(elm){
	activate(elm);

	let page = open_modal("/cluster-manager/invensync_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, false);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}



function showClusterDataClusterUser(elm){
	activate(elm);

	let page = open_modal("/cluster-manager/cluster_data_cm_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, false);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


function showOracleClusterUser(elm){
	activate(elm);

	let page = open_modal("/cluster-manager/oracle_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, false);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


function showCLBaseClusterUser(elm){
	activate(elm);

	let page = open_modal("/cluster-manager/cluster_sbase_v2", 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, false);
	closeAllPages(page,false);
	hideDashboardContents(true);
	
	
}


function goToStoreData(elm, store_id,  cluster_id){
	activate(elm);
	
	let link = "/cluster-manager/raw_data_v2?store_id="+ store_id;
	
	let page = open_modal(link, 'modal_on_container,no_close_button,page_containment', _('general_container'),false, undefined, true);
	closeAllPages(page,true);
	hideDashboardContents(true);
	
	
	
}


// =-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=
// Cluster Manager Section End =======================
// =-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=-=




// Utilities
async function hideDashboardContents(hide=false){
	
	if(hide){
	_('header_title').classList.add("slideOut");
	_('dash_contents').classList.add("slideOut");
	await sleep(200);
	
	_('header_title').classList.add("hide_main_con");
	// _('dash_title_top').classList.add("hide_from_view");
	_('dash_contents').classList.add("hide_from_view");
		
	}else{
		_('header_title').classList.remove("slideOut");
		_('header_title').classList.remove("hide_main_con");
		_('dash_contents').classList.remove("hide_from_view");		
		_('dash_contents').classList.remove("slideOut");
		// _('dash_title_top').classList.remove("hide_from_view");
		
	}

}


function closeAllPages(exclude=undefined,retain_elements=false){
	forceResize = true;
	
	let containment = _('general_container').getElementsByClassName('page_containment');
	
	if(!exclude){
		setTimeout(SPY.finishLoader, 1000);
	}
	
	
	try{
		hideDashboardContents(false);
	}catch(e){
		//--
	}
	for(each of containment){
		if(exclude){
			if(each.id == exclude.id){
				continue;
			}
		}
	
		let close_link = (each.getElementsByClassName("close_modal_rev")[0]);
		
		if(retain_elements){
			minimize_modalizer(close_link);
		}else{
			close_modalizer(close_link);
		}
		
	}
	
	try{
		closeSidebar();
	}catch(e){
		//---
	}
	
}

let gPage = undefined;
function okayG(elm){
	
	if(gPage){
		gPage.classList.remove("minimized_bubble");
		gPage.classList.remove("slideOutRight");
		return;
	}	
	gPage = open_modal("/chatbot?no_header=true", 'modal_on_container,no_close_button,chat_bot_modal',undefined, false, chatBubbleClosed, true);
}


function chatBubbleClosed(){
	gPage = undefined;
}


async function minimizeChatG(){
	console.log("Was called to Minimize the chat bubble");
	gPage.classList.add("slideOutRight");
	await sleep(300);
	gPage.classList.add("minimized_bubble");	
}
	
	
async function maximizeChatG(){
	console.log("Was called to Maximize the chat bubble");
	gPage.classList.toggle("full_screen_overide");

}
	

function closeSidebar(){
	document.documentElement.classList.remove('sidebar-open');
}


function toggleSidebarCollapse(){
	console.log("Element");
	toggleMobileSidebar();
}


